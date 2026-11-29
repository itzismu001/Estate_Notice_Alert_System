from unittest.mock import patch
from django.test import TransactionTestCase
from django.utils import timezone

from sources.models import Source
from documents.models import SourceDocument, ProcessingDispatch
from documents.services.dispatch_requests import create_processing_dispatch
from documents.services.dispatch_submission import (
    submit_processing_dispatch_detailed,
)
from documents.services.dispatch_recovery import recover_due_dispatches

PUBLISH = (
    "documents.services.dispatch_submission.publish_processing_task"
)


class SubmissionReportingTests(TransactionTestCase):

    def setUp(self):
        source = Source.objects.create(
            name="Reporting Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )
        self.document = SourceDocument.objects.create(
            source=source,
            title="Reporting Test PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )
        self.dispatch, _ = create_processing_dispatch(
            self.document.id
        )

    def submit(self):
        return submit_processing_dispatch_detailed(
            self.dispatch.id
        )

    def consume(self, dispatch):
        ProcessingDispatch.objects.filter(
            pk=dispatch.id
        ).update(
            status="CONSUMED",
            consumed_at=timezone.now(),
        )

    def test_successful_publication(self):
        with patch(PUBLISH):
            result = self.submit()

        self.assertTrue(result["publication_succeeded"])
        self.assertEqual(result["current_status"], "SUBMITTED")
        self.assertTrue(result["state_updated"])

    def test_publication_exception(self):
        with patch(PUBLISH, side_effect=ConnectionError):
            result = self.submit()

        self.assertFalse(result["publication_succeeded"])
        self.assertEqual(result["publication_outcome"], "unknown")
        self.assertEqual(result["current_status"], "RETRY_WAIT")

    def test_duplicate_submission(self):
        with patch(PUBLISH) as publish:
            self.submit()
            result = self.submit()

        self.assertEqual(
            result["publication_outcome"], "not_attempted"
        )
        publish.assert_called_once()

    def test_immediate_consumption(self):
        with patch(PUBLISH, side_effect=self.consume):
            result = self.submit()

        self.assertTrue(result["publication_succeeded"])
        self.assertEqual(result["current_status"], "CONSUMED")
        self.assertFalse(result["state_updated"])

    def test_cancelled_document(self):
        self.document.status = "COMPLETED"
        self.document.save()

        with patch(PUBLISH) as publish:
            result = self.submit()

        self.assertEqual(result["current_status"], "CANCELLED")
        self.assertEqual(
            result["publication_outcome"], "not_attempted"
        )
        publish.assert_not_called()

    def test_recovery_reports_consumed_state(self):
        with patch(PUBLISH, side_effect=self.consume):
            report = recover_due_dispatches(dry_run=False)

        result = report["results"][0]

        self.assertEqual(result["current_status"], "CONSUMED")
        self.assertEqual(
            result["publication_outcome"],
            "returned_successfully",
        )
        self.assertEqual(
            result["action"],
            "publication_returned_successfully",
        )

    def test_recovery_success_counters(self):
        with patch(PUBLISH):
            report = recover_due_dispatches(dry_run=False)

        self.assertEqual(report["publication_returned"], 1)
        self.assertEqual(report["submission_recorded"], 1)
        self.assertEqual(report["publication_unknown"], 0)
        self.assertEqual(report["state_changed"], 0)

    def test_recovery_failure_counters(self):
        with patch(PUBLISH, side_effect=ConnectionError):
            report = recover_due_dispatches(dry_run=False)

        self.assertEqual(report["publication_unknown"], 1)
        self.assertEqual(report["publication_returned"], 0)
        self.assertEqual(report["submission_recorded"], 0)

    def test_recovery_consumption_counters(self):
        with patch(PUBLISH, side_effect=self.consume):
            report = recover_due_dispatches(dry_run=False)

        self.assertEqual(report["publication_returned"], 1)
        self.assertEqual(report["submission_recorded"], 0)
        self.assertEqual(report["state_changed"], 1)

    def test_recovery_skipped_counters(self):
        self.document.status = "COMPLETED"
        self.document.save()

        with patch(PUBLISH) as publish:
            report = recover_due_dispatches(dry_run=False)

        self.assertEqual(report["publication_not_attempted"], 1)
        self.assertEqual(report["publication_returned"], 0)
        publish.assert_not_called()

    def test_dry_run_counters(self):
        report = recover_due_dispatches(dry_run=True)

        for counter in (
            "publication_returned",
            "publication_unknown",
            "publication_not_attempted",
            "submission_recorded",
            "state_changed",
        ):
            self.assertEqual(report[counter], 0)
