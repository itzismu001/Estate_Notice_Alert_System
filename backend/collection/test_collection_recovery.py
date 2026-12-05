from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionDispatch, CollectionExecutionAttempt, CollectionRun
from collection.services.collection_lifecycle import claim_collection_run
from collection.services.collection_recovery import recover_abandoned_collection_attempt
from collection.services.collection_requests import create_manual_collection_request
from collection.services.collection_dispatch_requests import create_collection_dispatch
from sources.models import Source


class CollectionRecoveryTests(TestCase):
    def setUp(self):
        self.source = Source.objects.create(name="Recovery Test", source_type=Source.SourceType.NEWSPAPER, is_active=True)
        self.run = create_manual_collection_request([{
            "source_id": self.source.id,
            "pdf_url": "https://example.test/paper.pdf",
            "title": "Recovery fixture",
        }])
        self.dispatch, _ = create_collection_dispatch(self.run.id)
        CollectionDispatch.objects.filter(pk=self.dispatch.pk).update(status=CollectionDispatch.Status.SUBMITTED)
        self.run, claimed = claim_collection_run(
            self.run.id, celery_task_id=self.dispatch.celery_task_id,
            dispatch_task_id=self.dispatch.celery_task_id,
        )
        self.assertTrue(claimed)
        self.attempt = self.run.execution_attempts.get()
        stale = timezone.now() - timedelta(seconds=600)
        CollectionRun.objects.filter(pk=self.run.pk).update(heartbeat_at=stale)
        CollectionExecutionAttempt.objects.filter(pk=self.attempt.pk).update(heartbeat_at=stale)
        self.run.refresh_from_db()
        self.attempt.refresh_from_db()

    def test_dry_run_performs_no_writes(self):
        before_run = CollectionRun.objects.filter(pk=self.run.pk).values().get()
        before_attempt = CollectionExecutionAttempt.objects.filter(pk=self.attempt.pk).values().get()
        result = recover_abandoned_collection_attempt(
            self.run.id, self.attempt.id, self.attempt.execution_token, dry_run=True,
        )
        self.assertTrue(result["would_recover"])
        self.assertEqual(CollectionRun.objects.filter(pk=self.run.pk).values().get(), before_run)
        self.assertEqual(CollectionExecutionAttempt.objects.filter(pk=self.attempt.pk).values().get(), before_attempt)
        self.assertEqual(self.run.dispatches.count(), 1)

    def test_recovery_revokes_owner_and_creates_new_dispatch_identity(self):
        result = recover_abandoned_collection_attempt(
            self.run.id, self.attempt.id, self.attempt.execution_token, dry_run=False,
        )
        self.assertTrue(result["recovered"])
        self.assertTrue(result["dispatch_created"])
        self.run.refresh_from_db()
        self.attempt.refresh_from_db()
        replacement = self.run.dispatches.get(status=CollectionDispatch.Status.PENDING)
        self.assertEqual(self.run.status, CollectionRun.Status.PENDING)
        self.assertIsNone(self.run.execution_token)
        self.assertIsNotNone(self.run.ownership_revoked_at)
        self.assertEqual(self.attempt.status, CollectionExecutionAttempt.Status.ABANDONED)
        self.assertNotEqual(replacement.celery_task_id, self.dispatch.celery_task_id)
        self.assertEqual(replacement.execution_retry_count, 1)

    def test_stale_worker_cannot_reclaim_or_finalize(self):
        from collection.services.collection_heartbeat import refresh_collection_heartbeat
        result = recover_abandoned_collection_attempt(
            self.run.id, self.attempt.id, self.attempt.execution_token, dry_run=False,
        )
        self.assertTrue(result["recovered"])
        self.assertFalse(refresh_collection_heartbeat(self.run.id, self.attempt.execution_token))

    def test_retry_exhaustion_marks_run_failed_without_replacement(self):
        CollectionExecutionAttempt.objects.filter(pk=self.attempt.pk).update(retry_count=3, max_retries=3)
        self.attempt.refresh_from_db()
        result = recover_abandoned_collection_attempt(
            self.run.id, self.attempt.id, self.attempt.execution_token, dry_run=False,
        )
        self.assertFalse(result["dispatch_created"])
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, CollectionRun.Status.FAILED)
        self.assertEqual(self.run.dispatches.count(), 1)
