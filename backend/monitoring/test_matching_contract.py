from django.test import TestCase

from companies.models import Company
from properties.models import Property, PropertyIdentifier
from notices.models import Notice, NoticeEntity

from matching.services.notice_entity_adapter import (
    convert_notice_entities,
)

from matching.services.property_comparison import (
    compare_property_to_candidates,
)

from matching.services.match_scoring import (
    calculate_match_score,
)


class MatchingContractTests(TestCase):

    def setUp(self):

        self.company = Company.objects.create(
            name="Test Builder Company",
            company_code="TEST-BUILDER",
            contact_person="Test Manager",
            email="test@example.com",
            phone="9999999999",
            address="Bengaluru",
            city="Bengaluru",
            postal_code="560001",
        )

        self.property = Property.objects.create(
            company=self.company,
            property_code="TEST-PROPERTY-001",
            project_name="Test Residential Project",
            property_type="RESIDENTIAL",
            current_owner="Test Owner",
            district="Bengaluru Rural",
            taluk="Devanahalli",
            hobli="Kasaba",
            village="Test Village",
        )

        PropertyIdentifier.objects.create(
            property=self.property,
            identifier_type="SURVEY",
            value="24",
            hissa_number="2",
        )

        self.property.monitoring_status = "ACTIVE"
        self.property.save()

        self.notice = Notice.objects.create(
            title="Test Property Public Notice",
            notice_text="Public notice for survey number 24/2.",
            status="APPROVED",
        )

    def add_entity(self, entity_type, value, confidence="HIGH"):

        return NoticeEntity.objects.create(
            notice=self.notice,
            entity_type=entity_type,
            value=value,
            confidence=confidence,
            source_text=value,
        )

    def add_matching_locations(self):

        self.add_entity(
            "LOCATION", "Village: Test Village"
        )

        self.add_entity(
            "LOCATION", "Taluk: Devanahalli"
        )

        self.add_entity(
            "LOCATION", "District: Bengaluru Rural"
        )

    def evaluate(self):

        candidates = convert_notice_entities(
            self.notice
        )

        comparison = compare_property_to_candidates(
            self.property,
            candidates,
        )

        scoring = calculate_match_score(
            comparison
        )

        return candidates, comparison, scoring

    def test_exact_survey_and_location(self):

        self.add_entity("SURVEY_NUMBER", "24/2")

        self.add_matching_locations()

        candidates, comparison, scoring = self.evaluate()

        self.assertEqual(
            comparison["decision"], "STRONG"
        )

        self.assertGreaterEqual(
            scoring["match_score"], 70
        )

        self.assertEqual(
            scoring["priority"],
            "HIGH_PRIORITY_REVIEW",
        )

    def test_kannada_survey_normalization(self):

        self.add_entity("SURVEY_NUMBER", "೨೪/೨")

        self.add_matching_locations()

        candidates, comparison, scoring = self.evaluate()

        self.assertEqual(
            candidates["identifiers"][0]["normalized_value"],
            "24/2",
        )

        self.assertEqual(
            comparison["decision"], "STRONG"
        )

    def test_different_survey_not_matched(self):

        self.add_entity("SURVEY_NUMBER", "99/5")

        self.add_matching_locations()

        candidates, comparison, scoring = self.evaluate()

        self.assertEqual(
            comparison["decision"], "NO_MATCH"
        )

        self.assertEqual(scoring["match_score"], 0)

    def test_different_hissa_not_matched(self):

        self.add_entity("SURVEY_NUMBER", "24/3")

        self.add_matching_locations()

        candidates, comparison, scoring = self.evaluate()

        self.assertEqual(
            comparison["decision"], "NO_MATCH"
        )

    def test_conflicting_location(self):

        self.add_entity("SURVEY_NUMBER", "24/2")

        self.add_entity(
            "LOCATION", "Village: Different Village"
        )

        candidates, comparison, scoring = self.evaluate()

        self.assertEqual(
            comparison["decision"], "CONFLICT"
        )

        self.assertLessEqual(
            scoring["match_score"], 39
        )

    def test_missing_location_evidence(self):

        self.add_entity("SURVEY_NUMBER", "24/2")

        candidates, comparison, scoring = self.evaluate()

        self.assertEqual(
            comparison["decision"], "INSUFFICIENT"
        )

        self.assertLessEqual(
            scoring["match_score"], 29
        )

    def test_ambiguous_identifiers(self):

        self.add_entity("SURVEY_NUMBER", "24/2")
        self.add_entity("SURVEY_NUMBER", "99/5")

        self.add_matching_locations()

        candidates, comparison, scoring = self.evaluate()

        self.assertEqual(
            comparison["decision"], "AMBIGUOUS"
        )

        self.assertLessEqual(
            scoring["match_score"], 39
        )

    def test_low_confidence_requires_review(self):

        self.add_entity(
            "SURVEY_NUMBER", "24/2", confidence="LOW"
        )

        self.add_matching_locations()

        candidates, comparison, scoring = self.evaluate()

        self.assertTrue(
            scoring["low_confidence_identifiers"]
        )

        self.assertNotEqual(
            scoring["priority"],
            "HIGH_PRIORITY_REVIEW",
        )

    def test_no_automatic_alert_permission(self):

        self.add_entity("SURVEY_NUMBER", "24/2")

        self.add_matching_locations()

        candidates, comparison, scoring = self.evaluate()

        self.assertFalse(
            comparison["automatic_alert_allowed"]
        )

        self.assertFalse(
            scoring["automatic_alert_allowed"]
        )

    def test_evidence_references_preserved(self):

        entity = self.add_entity(
            "SURVEY_NUMBER", "24/2"
        )

        self.add_matching_locations()

        candidates, comparison, scoring = self.evaluate()

        evidence = comparison["matched_identifiers"][0]

        self.assertEqual(
            evidence["entity_id"], entity.id
        )

        self.assertEqual(
            evidence["property_identifier_id"],
            self.property.identifiers.first().id,
        )

        self.assertEqual(
            evidence["source_text"], "24/2"
        )
