from collection.test_execution_attempt_helpers import simulate_replacement_attempt

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from uuid import uuid4

from django.db import (
    connection,
    connections,
    close_old_connections,
    transaction,
)

from django.test import TransactionTestCase
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionRunDocument,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
)

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
    lock_collection_execution_owner,
)

from collection.services.collection_heartbeat import (
    refresh_collection_heartbeat,
)

from collection.services.pdf_registration import (
    register_pdf_file,
)

from documents.models import (
    SourceDocument,
    ProcessingDispatch,
)

from sources.models import Source


class ConcurrentOwnershipRevocationTests(
    TransactionTestCase
):

    def setUp(self):

        if connection.vendor != "postgresql":
            self.skipTest(
                "PostgreSQL row locking required"
            )

        directory = TemporaryDirectory()

        self.addCleanup(directory.cleanup)

        self.root = Path(directory.name)

        self.media = self.root / "media"

        self.enterContext(
            self.settings(MEDIA_ROOT=self.media)
        )

        self.pdf = self.root / "sample.pdf"

        self.pdf.write_bytes(
            b"%PDF-1.4\nConcurrent ownership test\n"
        )

        self.source = Source.objects.create(
            name="Concurrent Ownership Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        run = CollectionRun.objects.create()

        self.run, claimed = claim_collection_run(
            run.id
        )

        self.assertTrue(claimed)

        self.run_id = self.run.id

        self.token = self.run.execution_token

    def thread_call(self, function):

        close_old_connections()

        try:
            return function()

        finally:
            connections.close_all()

    def register(self, token=None):

        if token is None:
            token = self.token

        return register_pdf_file(
            source=self.source,
            collection_run=self.run,
            input_path=self.pdf,
            title="Concurrent ownership PDF",
            execution_token=token,
            auto_dispatch=False,
        )

    def revoke(self):

        with transaction.atomic():

            try:

                run = lock_collection_execution_owner(
                    collection_run_id=self.run_id,
                    execution_token=self.token,
                )

            except CollectionExecutionOwnershipLost:

                return False

            run.ownership_revoked_at = timezone.now()

            run.save(
                update_fields=[
                    "ownership_revoked_at",
                ]
            )

            return True

    def finalize(self):

        return finalize_collection_run(
            self.run_id,
            execution_token=self.token,
            successful=1,
            failed=0,
        )

    def assert_no_registration(self):

        self.assertEqual(
            SourceDocument.objects.count(), 0
        )

        self.assertEqual(
            CollectionRunDocument.objects.count(), 0
        )

        self.assertEqual(
            ProcessingDispatch.objects.count(), 0
        )

        self.assertFalse(
            list(self.media.rglob("*.pdf"))
        )

        self.assertFalse(
            list(self.media.rglob("*.part"))
        )

    def run_ordered(self, first, second):

        """
        Execute competing operations using separate
        connections while the first transaction holds
        the collection row lock.
        """

        first_locked = Event()
        second_started = Event()
        release_first = Event()

        def first_operation():

            with transaction.atomic():

                CollectionRun.objects.select_for_update().get(
                    pk=self.run_id
                )

                result = first()

                first_locked.set()

                if not release_first.wait(15):
                    raise TimeoutError(
                        "First transaction release timeout"
                    )

                return result

        def second_operation():

            second_started.set()

            return second()

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            first_future = executor.submit(
                self.thread_call,
                first_operation,
            )

            try:

                self.assertTrue(
                    first_locked.wait(15)
                )

                second_future = executor.submit(
                    self.thread_call,
                    second_operation,
                )

                self.assertTrue(
                    second_started.wait(15)
                )

            finally:

                release_first.set()

            first_result = first_future.result(
                timeout=30
            )

            try:

                second_result = second_future.result(
                    timeout=30
                )

            except CollectionExecutionOwnershipLost:

                second_result = "OWNERSHIP_LOST"

        return first_result, second_result

    def test_revocation_before_registration(self):

        revoked, registration = self.run_ordered(
            self.revoke,
            self.register,
        )

        self.assertTrue(revoked)

        self.assertEqual(
            registration,
            "OWNERSHIP_LOST",
        )

        self.assert_no_registration()

    def test_registration_before_revocation(self):

        registration, revoked = self.run_ordered(
            self.register,
            self.revoke,
        )

        document, duplicate = registration

        self.assertFalse(duplicate)

        self.assertTrue(revoked)

        self.assertTrue(
            SourceDocument.objects.filter(
                pk=document.id
            ).exists()
        )

        self.assertEqual(
            CollectionRunDocument.objects.filter(
                collection_run_id=self.run_id
            ).count(),
            1,
        )

        self.assertTrue(
            (self.media / document.file_path).exists()
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.register()

    def test_revocation_before_finalization(self):

        revoked, finalized = self.run_ordered(
            self.revoke,
            self.finalize,
        )

        self.assertTrue(revoked)

        self.assertEqual(
            finalized,
            "OWNERSHIP_LOST",
        )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            CollectionRun.Status.RUNNING,
        )

        self.assertIsNone(self.run.finished_at)

        self.assertEqual(
            self.run.successful_documents, 0
        )

    def test_finalization_before_revocation(self):

        finalized, revoked = self.run_ordered(
            self.finalize,
            self.revoke,
        )

        self.assertEqual(
            finalized.status,
            CollectionRun.Status.COMPLETED,
        )

        self.assertFalse(revoked)

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            CollectionRun.Status.COMPLETED,
        )

        self.assertEqual(
            self.run.successful_documents, 1
        )

        self.assertIsNone(
            self.run.ownership_revoked_at
        )

    def test_replacement_rejects_old_registration(self):

        replacement_token = uuid4()

        def replace_owner():

            simulate_replacement_attempt(
                self.run_id,
                replacement_token,
            )

            return replacement_token

        replacement, registration = self.run_ordered(
            replace_owner,
            self.register,
        )

        self.assertEqual(
            replacement,
            replacement_token,
        )

        self.assertEqual(
            registration,
            "OWNERSHIP_LOST",
        )

        self.assert_no_registration()

        document, duplicate = self.register(
            token=replacement_token
        )

        self.assertFalse(duplicate)

        self.assertIsNotNone(document.pk)

    def test_revocation_before_heartbeat(self):

        original_heartbeat = self.run.heartbeat_at

        def heartbeat():

            return refresh_collection_heartbeat(
                self.run_id,
                self.token,
            )

        revoked, refreshed = self.run_ordered(
            self.revoke,
            heartbeat,
        )

        self.assertTrue(revoked)

        self.assertFalse(refreshed)

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.heartbeat_at,
            original_heartbeat,
        )

    def test_heartbeat_before_revocation(self):

        def heartbeat():

            return refresh_collection_heartbeat(
                self.run_id,
                self.token,
            )

        refreshed, revoked = self.run_ordered(
            heartbeat,
            self.revoke,
        )

        self.assertTrue(refreshed)

        self.assertTrue(revoked)

        self.run.refresh_from_db()

        self.assertIsNotNone(
            self.run.ownership_revoked_at
        )

        heartbeat_after_revocation = (
            self.run.heartbeat_at
        )

        self.assertFalse(heartbeat())

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.heartbeat_at,
            heartbeat_after_revocation,
        )
