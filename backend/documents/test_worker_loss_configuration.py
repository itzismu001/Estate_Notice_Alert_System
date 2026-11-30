from django.test import SimpleTestCase

from config.celery import app

from documents.tasks import (
    process_source_document_task,
)


class WorkerLossConfigurationTests(SimpleTestCase):

    def test_processing_task_uses_late_acknowledgment(self):

        self.assertTrue(
            process_source_document_task.acks_late
        )

    def test_processing_task_rejects_on_worker_loss(self):

        self.assertTrue(
            process_source_document_task.reject_on_worker_lost
        )

    def test_normal_failures_are_acknowledged(self):

        self.assertTrue(
            process_source_document_task.acks_on_failure_or_timeout
        )

    def test_processing_task_tracks_started_state(self):

        self.assertTrue(
            process_source_document_task.track_started
        )

    def test_global_acknowledgment_policy_unchanged(self):

        self.assertFalse(
            app.conf.task_acks_late
        )

    def test_global_worker_loss_policy_unchanged(self):

        self.assertFalse(
            app.conf.task_reject_on_worker_lost
        )

    def test_global_started_tracking_unchanged(self):

        self.assertFalse(
            app.conf.task_track_started
        )

    def test_processing_task_name_unchanged(self):

        self.assertEqual(
            process_source_document_task.name,
            "documents.process_source_document",
        )
