from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionRun
from collection.serializers import CollectionRunSerializer
from collection.admin import CollectionRunAdmin

from django.contrib.admin import AdminSite


class CollectionExecutionTrackingTests(TestCase):

    def test_legacy_execution_defaults(self):

        run = CollectionRun.objects.create()

        self.assertIsNone(run.execution_token)
        self.assertIsNone(run.heartbeat_at)
        self.assertIsNone(run.ownership_revoked_at)

        self.assertEqual(run.worker_hostname, "")
        self.assertEqual(run.celery_task_id, "")

    def test_multiple_null_execution_tokens_allowed(self):

        first = CollectionRun.objects.create()
        second = CollectionRun.objects.create()

        self.assertIsNone(first.execution_token)
        self.assertIsNone(second.execution_token)

    def test_execution_metadata_persistence(self):

        token = uuid4()
        now = timezone.now()

        run = CollectionRun.objects.create(
            status=CollectionRun.Status.RUNNING,
            execution_token=token,
            execution_started_at=now,
            heartbeat_at=now,
            worker_hostname="collection-worker@test",
            celery_task_id="test-task-id",
        )

        run.refresh_from_db()

        self.assertEqual(run.execution_token, token)
        self.assertEqual(run.heartbeat_at, now)

        self.assertEqual(
            run.worker_hostname,
            "collection-worker@test",
        )

        self.assertEqual(
            run.celery_task_id,
            "test-task-id",
        )

    def test_execution_token_uniqueness(self):

        token = uuid4()

        CollectionRun.objects.create(
            execution_token=token
        )

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                CollectionRun.objects.create(
                    execution_token=token
                )

    def test_distinct_execution_tokens_allowed(self):

        first = CollectionRun.objects.create(
            execution_token=uuid4()
        )

        second = CollectionRun.objects.create(
            execution_token=uuid4()
        )

        self.assertNotEqual(
            first.execution_token,
            second.execution_token,
        )

    def test_ownership_revocation_persistence(self):

        now = timezone.now()

        run = CollectionRun.objects.create(
            status=CollectionRun.Status.FAILED,
            execution_token=uuid4(),
            ownership_revoked_at=now,
        )

        run.refresh_from_db()

        self.assertEqual(
            run.ownership_revoked_at,
            now,
        )

    def test_serializer_excludes_execution_token(self):

        run = CollectionRun.objects.create(
            execution_token=uuid4()
        )

        data = CollectionRunSerializer(run).data

        self.assertNotIn(
            "execution_token",
            data,
        )

    def test_serializer_exposes_monitoring_fields(self):

        run = CollectionRun.objects.create()

        data = CollectionRunSerializer(run).data

        for field in (
            "heartbeat_at",
            "worker_hostname",
            "celery_task_id",
            "ownership_revoked_at",
        ):

            self.assertIn(field, data)

    def test_execution_metadata_is_read_only(self):

        serializer = CollectionRunSerializer()

        for field in (
            "heartbeat_at",
            "worker_hostname",
            "celery_task_id",
            "ownership_revoked_at",
        ):

            self.assertTrue(
                serializer.fields[field].read_only
            )

    def test_admin_excludes_execution_token(self):

        model_admin = CollectionRunAdmin(
            CollectionRun,
            AdminSite(),
        )

        self.assertIn(
            "execution_token",
            model_admin.exclude,
        )

    def test_admin_execution_metadata_read_only(self):

        model_admin = CollectionRunAdmin(
            CollectionRun,
            AdminSite(),
        )

        for field in (
            "heartbeat_at",
            "worker_hostname",
            "celery_task_id",
            "ownership_revoked_at",
        ):

            self.assertIn(
                field,
                model_admin.readonly_fields,
            )
