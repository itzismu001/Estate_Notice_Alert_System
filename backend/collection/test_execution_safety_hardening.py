from datetime import timedelta
from unittest.mock import patch

from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
)

from collection.services.registration_ownership import (
    lock_registration_owner,
)

from collection.services.abandoned_collection_detection import (
    inspect_abandoned_collection_runs,
)


class ExecutionSafetyHardeningTests(TestCase):

    def test_monitored_legacy_registration_requires_token(self):

        run = CollectionRun.objects.create(
            heartbeat_enabled=True,
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            with transaction.atomic():

                lock_registration_owner(
                    collection_run_id=run.id,
                )

    def test_unclaimed_legacy_registration_still_allowed(self):

        run = CollectionRun.objects.create()

        with transaction.atomic():

            locked = lock_registration_owner(
                collection_run_id=run.id,
            )

        self.assertEqual(locked.id, run.id)

    def test_inspection_uses_single_timestamp(self):

        now = timezone.now()

        run = CollectionRun.objects.create()

        run, claimed = claim_collection_run(
            run.id,
            heartbeat_enabled=True,
        )

        self.assertTrue(claimed)

        CollectionRun.objects.filter(
            pk=run.id
        ).update(
            heartbeat_at=now - timedelta(seconds=300),
            execution_started_at=now - timedelta(seconds=360),
        )

        with patch(
            "collection.services."
            "abandoned_collection_detection.timezone.now",
            return_value=now,
        ) as clock:

            report = inspect_abandoned_collection_runs()

        clock.assert_called_once()

        self.assertEqual(report["selected"], 1)

        self.assertEqual(
            report["results"][0]["heartbeat_age_seconds"],
            300,
        )
