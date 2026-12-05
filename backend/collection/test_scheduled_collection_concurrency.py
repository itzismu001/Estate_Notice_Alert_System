from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import close_old_connections
from django.test import TransactionTestCase
from django.utils import timezone

from collection.models import CollectionRun, ScheduledCollectionSource
from collection.services.collection_requests import create_scheduled_collection_request
from sources.models import Source


class ScheduledCollectionConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def test_concurrent_scheduler_invocations_create_one_request(self):
        source = Source.objects.create(name="Hindustan Times Delhi", source_type=Source.SourceType.NEWSPAPER, is_active=True)
        schedule = ScheduledCollectionSource.objects.create(source=source)
        barrier = Barrier(8)
        day = timezone.localdate()

        def create_request():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return create_scheduled_collection_request(
                    source_id=source.id,
                    publication_date=day,
                    schedule_id=schedule.id,
                ).id
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _index: create_request(), range(8)))

        self.assertEqual(len(set(results)), 1)
        self.assertEqual(CollectionRun.objects.filter(scheduled_source=schedule, scheduled_local_date=day).count(), 1)
