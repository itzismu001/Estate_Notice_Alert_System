from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import (
    connection,
    connections,
    close_old_connections,
)

from django.test import TransactionTestCase

from matching.models import (
    PropertyMatch,
    PropertyMatchEvidence,
)

from matching.services.match_persistence import (
    persist_property_match,
)

from matching import test_match_persistence as fixtures


@skipUnless(
    connection.vendor == "postgresql",
    "Requires PostgreSQL row locking",
)
class MatchConcurrencyTests(TransactionTestCase):

    def setUp(self):

        fixtures.MatchPersistenceTests.setUp(self)

    def execute_workers(self, count):

        barrier = Barrier(count)

        property_id = self.prop.pk
        notice_id = self.notice.pk
        links = tuple(self.links)

        def worker():

            close_old_connections()

            try:

                with connection.cursor() as cursor:
                    cursor.execute(
                        "SET lock_timeout = '10s'"
                    )
                    cursor.execute(
                        "SET statement_timeout = '20s'"
                    )

                barrier.wait(timeout=15)

                return persist_property_match(
                    property_id=property_id,
                    notice_id=notice_id,
                    verified_associations=links,
                )

            finally:
                connections.close_all()

        with ThreadPoolExecutor(
            max_workers=count
        ) as executor:

            futures = [
                executor.submit(worker)
                for _ in range(count)
            ]

            return [
                future.result(timeout=40)
                for future in futures
            ]

    def assert_single_match(self, results, workers):

        statuses = [
            result["status"]
            for result in results
        ]

        self.assertEqual(
            statuses.count("CREATED"),
            1,
        )

        self.assertEqual(
            statuses.count("EXISTS"),
            workers - 1,
        )

        self.assertEqual(
            PropertyMatch.objects.count(),
            1,
        )

        match = PropertyMatch.objects.get()

        self.assertEqual(
            match.review_status,
            "PENDING_REVIEW",
        )

        self.assertEqual(
            {result["match_id"] for result in results},
            {match.pk},
        )

        self.assertTrue(match.evidence.exists())

        self.assertEqual(
            match.evidence.filter(
                field_name="SURVEY"
            ).count(),
            1,
        )

        self.assertEqual(
            match.evidence.filter(
                field_name="village"
            ).count(),
            1,
        )

        self.assertEqual(
            match.evidence.filter(
                field_name="taluk"
            ).count(),
            1,
        )

        for result in results:
            self.assertFalse(
                result["automatic_alert_allowed"]
            )

    def test_two_simultaneous_workers(self):

        results = self.execute_workers(2)

        self.assert_single_match(results, 2)

    def test_three_simultaneous_workers(self):

        results = self.execute_workers(3)

        self.assert_single_match(results, 3)

    def test_five_simultaneous_workers(self):

        results = self.execute_workers(5)

        self.assert_single_match(results, 5)

    def test_repeated_concurrent_execution(self):

        self.execute_workers(3)

        before = list(
            PropertyMatchEvidence.objects
            .order_by("pk")
            .values()
        )

        results = self.execute_workers(3)

        self.assertTrue(
            all(
                result["status"] == "EXISTS"
                for result in results
            )
        )

        self.assertEqual(
            PropertyMatch.objects.count(),
            1,
        )

        self.assertEqual(
            before,
            list(
                PropertyMatchEvidence.objects
                .order_by("pk")
                .values()
            ),
        )

    def test_confirmed_match_preserved(self):

        self.execute_workers(2)

        match = PropertyMatch.objects.get()

        match.review_status = "CONFIRMED"
        match.save(update_fields=["review_status"])

        self.execute_workers(3)

        match.refresh_from_db()

        self.assertEqual(
            match.review_status,
            "CONFIRMED",
        )

        self.assertEqual(
            PropertyMatch.objects.count(),
            1,
        )

    def test_rejected_match_preserved(self):

        self.execute_workers(2)

        match = PropertyMatch.objects.get()

        match.review_status = "REJECTED"
        match.save(update_fields=["review_status"])

        self.execute_workers(3)

        match.refresh_from_db()

        self.assertEqual(
            match.review_status,
            "REJECTED",
        )

        self.assertEqual(
            PropertyMatch.objects.count(),
            1,
        )
