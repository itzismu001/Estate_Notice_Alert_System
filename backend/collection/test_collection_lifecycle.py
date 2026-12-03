from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
)

from django.test import TestCase

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    CollectionLifecycleError,
    claim_collection_run,
    determine_collection_status,
    finalize_collection_run,
)


class CollectionLifecycleTests(TestCase):

    def setUp(self):
        self.run = CollectionRun.objects.create()

    def claim(self):
        run, claimed = claim_collection_run(self.run.id)

        if claimed:
            self.execution_token = run.execution_token

        return run, claimed

    def finalize(self, successful=1, failed=0):
        return finalize_collection_run(
            self.run.id,
            execution_token=getattr(
                self, "execution_token", None
            ),
            successful=successful,
            failed=failed,
            error_message="Test collection error",
        )

    def test_pending_run_can_be_claimed(self):
        run, claimed = self.claim()

        self.assertTrue(claimed)
        self.assertEqual(run.status, "RUNNING")
        self.assertIsNone(run.finished_at)

    def test_running_run_cannot_be_claimed_again(self):
        self.claim()

        run, claimed = self.claim()

        self.assertFalse(claimed)
        self.assertEqual(run.status, "RUNNING")

    def test_terminal_runs_cannot_be_claimed(self):
        for status in [
            "COMPLETED",
            "FAILED",
            "PARTIAL",
        ]:
            with self.subTest(status=status):
                run = CollectionRun.objects.create(
                    status=status
                )

                result, claimed = claim_collection_run(
                    run.id
                )

                self.assertFalse(claimed)
                self.assertEqual(result.status, status)

    def test_successful_collection(self):
        self.claim()

        run = self.finalize(
            successful=3,
            failed=0,
        )

        self.assertEqual(run.status, "COMPLETED")
        self.assertEqual(run.total_documents, 3)
        self.assertEqual(run.successful_documents, 3)
        self.assertEqual(run.failed_documents, 0)
        self.assertIsNotNone(run.finished_at)
        self.assertEqual(run.error_message, "")

    def test_partial_collection(self):
        self.claim()

        run = self.finalize(
            successful=2,
            failed=1,
        )

        self.assertEqual(run.status, "PARTIAL")
        self.assertEqual(run.total_documents, 3)
        self.assertEqual(run.successful_documents, 2)
        self.assertEqual(run.failed_documents, 1)
        self.assertIsNotNone(run.finished_at)
        self.assertEqual(
            run.error_message,
            "Test collection error",
        )

    def test_failed_collection(self):
        self.claim()

        run = self.finalize(
            successful=0,
            failed=2,
        )

        self.assertEqual(run.status, "FAILED")
        self.assertEqual(run.total_documents, 2)
        self.assertEqual(run.failed_documents, 2)
        self.assertIsNotNone(run.finished_at)

    def test_pending_run_cannot_be_finalized(self):
        with self.assertRaises(CollectionExecutionOwnershipLost):
            self.finalize()

        self.run.refresh_from_db()

        self.assertEqual(self.run.status, "PENDING")
        self.assertIsNone(self.run.finished_at)

    def test_terminal_run_cannot_be_finalized_again(self):
        self.claim()

        original = self.finalize(
            successful=3,
            failed=0,
        )

        with self.assertRaises(CollectionExecutionOwnershipLost):
            self.finalize(
                successful=0,
                failed=5,
            )

        self.run.refresh_from_db()

        self.assertEqual(self.run.status, "COMPLETED")
        self.assertEqual(self.run.total_documents, 3)
        self.assertEqual(
            self.run.finished_at,
            original.finished_at,
        )

    def test_negative_counts_are_rejected(self):
        self.claim()

        with self.assertRaises(CollectionLifecycleError):
            self.finalize(
                successful=-1,
                failed=2,
            )

        self.run.refresh_from_db()

        self.assertEqual(self.run.status, "RUNNING")
        self.assertEqual(self.run.total_documents, 0)

    def test_empty_collection_is_rejected(self):
        self.claim()

        with self.assertRaises(CollectionLifecycleError):
            self.finalize(
                successful=0,
                failed=0,
            )

        self.run.refresh_from_db()

        self.assertEqual(self.run.status, "RUNNING")

    def test_invalid_count_types_are_rejected(self):
        for value in ["1", 1.5, True, None]:
            with self.subTest(value=value):
                with self.assertRaises(
                    CollectionLifecycleError
                ):
                    determine_collection_status(
                        value,
                        0,
                    )

    def test_claim_clears_previous_error(self):
        self.run.error_message = "Old error"

        self.run.save(
            update_fields=["error_message"]
        )

        run, claimed = self.claim()

        self.assertTrue(claimed)
        self.assertEqual(run.error_message, "")
