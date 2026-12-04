from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from notices.models import Notice, NoticeEntity

from notices.services.property_search import (
    SearchCriterion,
    match_notice,
    search_notices,
)

from notices.services.search_candidate_filter import (
    find_candidate_notice_ids,
)


class SearchOptimizationTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        def create_notice(title, status, entities):

            notice = Notice.objects.create(
                title=title,
                status=status,
                notice_type="PUBLIC_NOTICE",
            )

            NoticeEntity.objects.bulk_create([
                NoticeEntity(
                    notice=notice,
                    entity_type=field,
                    value=value,
                )
                for field, value in entities
            ])

            return notice

        cls.site = create_notice(
            "Matching site",
            Notice.Status.APPROVED,
            [
                ("PROPERTY_NUMBER", "Site No. ೧೨೫"),
                ("LOCATION", "Village: Ramanagara"),
                ("SURVEY_NUMBER", "123/4"),
            ],
        )

        cls.khata = create_notice(
            "Matching khata",
            Notice.Status.APPROVED,
            [
                ("PROPERTY_NUMBER", "Khata No. 125"),
                ("LOCATION", "Village: Ramanagara"),
            ],
        )

        cls.other = create_notice(
            "Different site",
            Notice.Status.APPROVED,
            [
                ("PROPERTY_NUMBER", "Site No. 1250"),
                ("LOCATION", "Village: Bengaluru"),
            ],
        )

        cls.pending = create_notice(
            "Pending notice",
            Notice.Status.NEEDS_REVIEW,
            [
                ("PROPERTY_NUMBER", "Site No. 125"),
            ],
        )

        cls.rejected = create_notice(
            "Rejected notice",
            Notice.Status.REJECTED,
            [
                ("PROPERTY_NUMBER", "Site No. 125"),
            ],
        )

    def criterion(
        self,
        field,
        value,
        mode="EXACT",
    ):

        return SearchCriterion(
            field_type=field,
            search_value=value,
            match_type=mode,
        )

    def site_criterion(self):

        return self.criterion(
            "PROPERTY_NUMBER",
            "Site 125",
        )

    def location_criterion(self):

        return self.criterion(
            "LOCATION",
            "Ramanagara",
            "CONTAINS",
        )

    def test_exact_candidate_selection(self):

        ids = find_candidate_notice_ids([
            self.site_criterion()
        ])

        self.assertEqual(ids, {self.site.pk})

    def test_all_criteria(self):

        ids = find_candidate_notice_ids([
            self.site_criterion(),
            self.location_criterion(),
        ], match_mode="ALL")

        self.assertEqual(ids, {self.site.pk})

    def test_any_criteria(self):

        ids = find_candidate_notice_ids([
            self.site_criterion(),
            self.location_criterion(),
        ], match_mode="ANY")

        self.assertEqual(
            ids,
            {self.site.pk, self.khata.pk},
        )

    def test_partial_matching(self):

        ids = find_candidate_notice_ids([
            self.criterion(
                "PROPERTY_NUMBER",
                "Site No. 125",
                "PARTIAL",
            )
        ])

        self.assertEqual(
            ids,
            {self.site.pk, self.other.pk},
        )

    def test_survey_prefix(self):

        ids = find_candidate_notice_ids([
            self.criterion(
                "SURVEY_NUMBER",
                "Survey No. 123/4",
            )
        ])

        self.assertEqual(ids, {self.site.pk})

    def test_invalid_identifier_prefix(self):

        ids = find_candidate_notice_ids([
            self.criterion(
                "SURVEY_NUMBER",
                "Site No. 123/4",
            )
        ])

        self.assertEqual(ids, set())

    def test_empty_identifier_number(self):

        ids = find_candidate_notice_ids([
            self.criterion(
                "PROPERTY_NUMBER",
                "Site No.",
            )
        ])

        self.assertEqual(ids, set())

    def test_notice_type_filter(self):

        ids = find_candidate_notice_ids(
            [self.site_criterion()],
            notice_type="COURT_NOTICE",
        )

        self.assertEqual(ids, set())

    def test_no_match_query_count(self):

        with CaptureQueriesContext(connection) as queries:

            results = search_notices([
                self.criterion(
                    "PROPERTY_NUMBER",
                    "Site No. 99999",
                )
            ])

        self.assertEqual(results, [])

        self.assertLessEqual(len(queries), 2)

    def test_optimized_results_equal_reference(self):

        scenarios = [

            [self.site_criterion()],

            [self.location_criterion()],

            [
                self.site_criterion(),
                self.location_criterion(),
            ],

            [
                self.criterion(
                    "PROPERTY_NUMBER",
                    "Site No. 125",
                    "PARTIAL",
                )
            ],

            [
                self.criterion(
                    "SURVEY_NUMBER",
                    "Survey No. 123/4",
                )
            ],

            [
                self.criterion(
                    "PROPERTY_NUMBER",
                    "Khatha No. 125",
                )
            ],

        ]

        for criteria in scenarios:

            for mode in ("ALL", "ANY"):

                with self.subTest(
                    criteria=criteria,
                    mode=mode,
                ):

                    reference = []

                    notices = Notice.objects.all().order_by(
                        "-created_at",
                        "-id",
                    )

                    for notice in notices:

                        result = match_notice(
                            notice,
                            criteria,
                            match_mode=mode,
                        )

                        if result:

                            reference.append(result)

                    reference.sort(
                        key=lambda item: item["matched_count"],
                        reverse=True,
                    )

                    actual = search_notices(
                        criteria,
                        match_mode=mode,
                    )

                    self.assertEqual(
                        [r["notice_id"] for r in actual],
                        [r["notice_id"] for r in reference],
                    )

                    self.assertEqual(
                        [r["matched_criteria"] for r in actual],
                        [r["matched_criteria"] for r in reference],
                    )
