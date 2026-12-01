from django.test import SimpleTestCase

from notices.services.property_search import (
    match_entity_value,
)


class TypedPropertySearchTests(SimpleTestCase):

    def matches(
        self,
        field,
        stored,
        query,
        match_type="EXACT",
    ):

        return match_entity_value(
            field_type=field,
            stored_value=stored,
            search_value=query,
            match_type=match_type,
        )

    def test_site_prefix_variation(self):

        self.assertTrue(self.matches(
            "PROPERTY_NUMBER",
            "Site No. 125",
            "Site 125",
        ))

    def test_khata_spelling_variation(self):

        self.assertTrue(self.matches(
            "PROPERTY_NUMBER",
            "Khatha No. 125",
            "Khata 125",
        ))

    def test_site_khata_conflict(self):

        self.assertFalse(self.matches(
            "PROPERTY_NUMBER",
            "Khata No. 125",
            "Site 125",
        ))

    def test_site_pid_conflict(self):

        self.assertFalse(self.matches(
            "PROPERTY_NUMBER",
            "PID No. 125",
            "Site 125",
        ))

    def test_pid_exact_match(self):

        self.assertTrue(self.matches(
            "PROPERTY_NUMBER",
            "PID No. 45-67-89",
            "PID 45-67-89",
        ))

    def test_survey_prefix_optional(self):

        self.assertTrue(self.matches(
            "SURVEY_NUMBER",
            "123/4",
            "Survey No. 123/4",
        ))

    def test_survey_boundary(self):

        self.assertFalse(self.matches(
            "SURVEY_NUMBER",
            "123/40",
            "Survey No. 123/4",
        ))

    def test_wrong_survey_prefix(self):

        self.assertFalse(self.matches(
            "SURVEY_NUMBER",
            "123/4",
            "Site No. 123/4",
        ))

    def test_plot_prefix_optional(self):

        self.assertTrue(self.matches(
            "PLOT_NUMBER",
            "25",
            "Plot No. 25",
        ))

    def test_subdivision_prefix_optional(self):

        self.assertTrue(self.matches(
            "SUBDIVISION_NUMBER",
            "123/4",
            "Subdivision No. 123/4",
        ))

    def test_tp_prefix_optional(self):

        self.assertTrue(self.matches(
            "TP_NUMBER",
            "45",
            "TP No. 45",
        ))

    def test_kannada_digits(self):

        self.assertTrue(self.matches(
            "PROPERTY_NUMBER",
            "Site No. ೧೨೫",
            "Site 125",
        ))

    def test_leading_zero_preserved(self):

        self.assertFalse(self.matches(
            "PROPERTY_NUMBER",
            "Site No. 00125",
            "Site 125",
        ))

    def test_untyped_property_number(self):

        self.assertTrue(self.matches(
            "PROPERTY_NUMBER",
            "125",
            "125",
        ))

    def test_untyped_site_search_blocked(self):

        self.assertFalse(self.matches(
            "PROPERTY_NUMBER",
            "Site No. 125",
            "125",
        ))

    def test_owner_search_unchanged(self):

        self.assertTrue(self.matches(
            "OWNER",
            "Ramesh Kumar",
            "ramesh kumar",
        ))

    def test_location_search_unchanged(self):

        self.assertTrue(self.matches(
            "LOCATION",
            "Village: Ramanagara",
            "Ramanagara",
            "CONTAINS",
        ))

    def test_partial_search_unchanged(self):

        self.assertTrue(self.matches(
            "SURVEY_NUMBER",
            "123/40",
            "123/4",
            "PARTIAL",
        ))
