from unittest.mock import patch

from django.db import connection
from django.test import TransactionTestCase

from collection.models import CollectionRun

from collection.services.collection_requests import (
    create_manual_collection_request,
)

from collection.services.collection_publication import (
    record_collection_publication_failure,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
)

from collection.tasks import (
    fetch_and_register_indupaper_daily,
)

from sources.models import Source


class PublicationHardeningTests(TransactionTestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Hindustan Times Delhi",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

    def create_request(self):

        return create_manual_collection_request([
            {
                "source_id": self.source.id,
                "pdf_url": (
                    "https://example.com/newspaper.pdf"
                ),
                "title": "Publication Test",
            }
        ])

    def test_sensitive_error_not_persisted(self):

        run = self.create_request()

        secret = (
            "redis://username:secret-password"
            "@localhost:6379"
        )

        updated, recorded = (
            record_collection_publication_failure(
                run.id,
                ConnectionError(secret),
            )
        )

        self.assertTrue(recorded)

        self.assertNotIn(
            "secret-password",
            updated.error_message,
        )

        self.assertNotIn(
            secret,
            updated.error_message,
        )

    def test_safe_error_preserves_pending_request(self):

        run = self.create_request()

        original_payload = run.request_payload

        record_collection_publication_failure(
            run.id,
            ConnectionError("Redis unavailable"),
        )

        run.refresh_from_db()

        self.assertEqual(run.status, "PENDING")

        self.assertEqual(
            run.request_payload,
            original_payload,
        )

        self.assertIsNone(run.finished_at)

        self.assertIn(
            "publication outcome unknown",
            run.error_message,
        )

    def test_claim_clears_publication_error(self):

        run = self.create_request()

        record_collection_publication_failure(
            run.id,
            ConnectionError("Redis unavailable"),
        )

        claimed_run, claimed = claim_collection_run(
            run.id
        )

        self.assertTrue(claimed)

        self.assertEqual(
            claimed_run.status,
            "RUNNING",
        )

        self.assertEqual(
            claimed_run.error_message,
            "",
        )

    def test_completed_request_remains_unchanged(self):

        run = self.create_request()

        owned_run, claimed = claim_collection_run(run.id)
        assert claimed

        finalize_collection_run(
            run.id,
            execution_token=owned_run.execution_token,
            successful=1,
            failed=0,
        )

        updated, recorded = (
            record_collection_publication_failure(
                run.id,
                ConnectionError("Late failure"),
            )
        )

        self.assertFalse(recorded)

        self.assertEqual(
            updated.status,
            "COMPLETED",
        )

        self.assertEqual(
            updated.error_message,
            "",
        )

    @patch(
        "collection.tasks."
        "execute_scheduled_collection_task.apply_async"
    )
    def test_scheduled_trigger_rejects_disabled_autocommit(
        self,
        mock_publish,
    ):

        connection.set_autocommit(False)

        try:

            with self.assertRaisesRegex(
                RuntimeError,
                "autocommit context",
            ):

                fetch_and_register_indupaper_daily.run()

        finally:

            connection.rollback()
            connection.set_autocommit(True)

        self.assertEqual(
            CollectionRun.objects.count(),
            0,
        )

        mock_publish.assert_not_called()

    @patch(
        "collection.tasks."
        "execute_scheduled_collection_task.apply_async"
    )
    def test_scheduled_warning_excludes_secret(
        self,
        mock_publish,
    ):

        mock_publish.side_effect = ConnectionError(
            "redis://user:secret-password@localhost"
        )

        with self.assertLogs(
            "collection.tasks",
            level="WARNING",
        ) as logs:

            result = (
                fetch_and_register_indupaper_daily.run()
            )

        self.assertEqual(
            result["publication_outcome"],
            "RETRY_WAIT",
        )

        self.assertNotIn(
            "secret-password",
            " ".join(logs.output),
        )

        run = CollectionRun.objects.get()

        self.assertEqual(run.status, "PENDING")

        self.assertNotIn(
            "secret-password",
            run.error_message,
        )
