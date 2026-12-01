"""Rollback-only property search performance benchmark."""

from time import perf_counter
from statistics import median
from uuid import uuid4

from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext

from notices.models import Notice, NoticeEntity

from notices.services.property_search import (
    SearchCriterion,
    search_notices,
)


def run_benchmark():

    with connection.cursor() as cursor:

        cursor.execute("SELECT current_database()")

        database = cursor.fetchone()[0]

    assert database == "estate_notice_integration_test", (
        "Benchmark must use the isolated database."
    )

    original_notice_count = Notice.objects.count()

    original_entity_count = NoticeEntity.objects.count()

    token = uuid4().hex[:10]

    print("Database:", database)
    print("Existing notices:", original_notice_count)
    print("Existing entities:", original_entity_count)

    with transaction.atomic():

        for size in [1000, 5000, 10000]:

            current_count = Notice.objects.filter(
                title__startswith=f"BENCHMARK-{token}-"
            ).count()

            additional = size - current_count

            notices = [

                Notice(
                    title=f"BENCHMARK-{token}-{index}",
                    notice_type="PUBLIC_NOTICE",
                    notice_text="Synthetic benchmark notice",
                    status=Notice.Status.APPROVED,
                    confidence=Notice.Confidence.LOW,
                )

                for index in range(
                    current_count,
                    current_count + additional,
                )
            ]

            notices = Notice.objects.bulk_create(
                notices,
                batch_size=1000,
            )

            entities = []

            for index, notice in enumerate(
                notices,
                start=current_count,
            ):

                entities.extend([

                    NoticeEntity(
                        notice=notice,
                        entity_type="PROPERTY_NUMBER",
                        value=f"Site No. {token}-{index}",
                        confidence=Notice.Confidence.LOW,
                        source_text="Synthetic benchmark",
                    ),

                    NoticeEntity(
                        notice=notice,
                        entity_type="SURVEY_NUMBER",
                        value=f"{token}-{index}/4",
                        confidence=Notice.Confidence.LOW,
                        source_text="Synthetic benchmark",
                    ),

                    NoticeEntity(
                        notice=notice,
                        entity_type="LOCATION",
                        value=f"Village: Benchmark-{token}-{index % 100}",
                        confidence=Notice.Confidence.LOW,
                        source_text="Synthetic benchmark",
                    ),

                ])

            NoticeEntity.objects.bulk_create(
                entities,
                batch_size=2000,
            )

            scenarios = {

                "SITE_EXACT": [
                    SearchCriterion(
                        field_type="PROPERTY_NUMBER",
                        search_value=f"Site {token}-500",
                        match_type="EXACT",
                    )
                ],

                "SURVEY_EXACT": [
                    SearchCriterion(
                        field_type="SURVEY_NUMBER",
                        search_value=f"{token}-500/4",
                        match_type="EXACT",
                    )
                ],

                "LOCATION_CONTAINS": [
                    SearchCriterion(
                        field_type="LOCATION",
                        search_value=f"Benchmark-{token}-25",
                        match_type="CONTAINS",
                    )
                ],

                "MULTI_CRITERIA": [
                    SearchCriterion(
                        field_type="PROPERTY_NUMBER",
                        search_value=f"Site {token}-500",
                        match_type="EXACT",
                    ),
                    SearchCriterion(
                        field_type="LOCATION",
                        search_value=f"Village: Benchmark-{token}-0",
                        match_type="EXACT",
                    ),
                ],

                "NO_MATCH": [
                    SearchCriterion(
                        field_type="PROPERTY_NUMBER",
                        search_value=f"Site {token}-999999",
                        match_type="EXACT",
                    )
                ],

            }

            print(f"\n{'=' * 65}")
            print("BENCHMARK NOTICES:", size)
            print("BENCHMARK ENTITIES:", size * 3)
            print("=" * 65)

            for name, criteria in scenarios.items():

                # Warm-up execution.
                search_notices(
                    criteria,
                    match_mode="ALL",
                )

                timings = []

                for _ in range(5):

                    start = perf_counter()

                    results = search_notices(
                        criteria,
                        match_mode="ALL",
                    )

                    elapsed = (
                        perf_counter() - start
                    ) * 1000

                    timings.append(elapsed)

                with CaptureQueriesContext(connection) as queries:

                    results = search_notices(
                        criteria,
                        match_mode="ALL",
                    )

                expected = {
                    "SITE_EXACT": 1,
                    "SURVEY_EXACT": 1,
                    "LOCATION_CONTAINS": size // 100,
                    "MULTI_CRITERIA": 1,
                    "NO_MATCH": 0,
                }[name]

                assert len(results) == expected, (
                    name,
                    len(results),
                    expected,
                )

                print(
                    f"{name:22s}"
                    f" | Median: {median(timings):9.2f} ms"
                    f" | Max: {max(timings):9.2f} ms"
                    f" | Queries: {len(queries):4d}"
                    f" | Matches: {len(results)}"
                )

        transaction.set_rollback(True)

    assert Notice.objects.count() == original_notice_count

    assert NoticeEntity.objects.count() == original_entity_count

    print("\nDATABASE ROLLBACK: PASSED")
    print("ORIGINAL DATA PRESERVED")
    print("BENCHMARK COMPLETED SUCCESSFULLY")


run_benchmark()
