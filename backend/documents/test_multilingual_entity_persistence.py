from django.test import SimpleTestCase

from notices.services.multilingual_processor import (
    process_multilingual_notice,
)


class MultilingualEntityContractTests(SimpleTestCase):

    def setUp(self):
        self.text = """PUBLIC NOTICE
Survey No 456/2, Plot No 18
Village Devanahalli
District Bengaluru Rural
Raise objections within 14 days."""

        self.result = process_multilingual_notice(
            self.text
        )

    def test_candidate_retained(self):
        self.assertTrue(
            self.result["retain_candidate"]
        )

    def test_manual_review_required(self):
        self.assertTrue(
            self.result["requires_review"]
        )

    def test_not_verified(self):
        self.assertFalse(
            self.result["verified"]
        )

    def test_alert_disabled(self):
        self.assertFalse(
            self.result["eligible_for_alert"]
        )

    def test_fields_available(self):
        self.assertIsInstance(
            self.result["fields"],
            dict
        )

    def test_validation_contract_available(self):
        for key in [
            "ocr_validation",
            "location_validation",
            "party_validation",
            "measurement_validation",
            "deadline_validation",
        ]:
            with self.subTest(validation=key):
                self.assertIn(key, self.result)


from copy import deepcopy

from notices.services.multilingual_entity_persistence import (
    build_multilingual_entities,
)


class MultilingualIdentifierMapperTests(SimpleTestCase):

    def setUp(self):

        self.text = """PUBLIC NOTICE
Survey No 456/2, Plot No 18
Village Devanahalli
District Bengaluru Rural
Raise objections within 14 days."""

        self.result = process_multilingual_notice(
            self.text
        )

    def get_entities(self, result=None):

        return build_multilingual_entities(
            self.result if result is None else result
        )

    def get_values(self, result=None):

        return {
            (entity["entity_type"], entity["value"])
            for entity in self.get_entities(result)
        }

    def test_identifier_mapping(self):

        values = self.get_values()

        self.assertIn(
            ("SURVEY_NUMBER", "456/2"),
            values
        )

        self.assertIn(
            ("PLOT_NUMBER", "18"),
            values
        )

    def test_candidate_confidence_low(self):

        entities = self.get_entities()

        self.assertTrue(entities)

        for entity in entities:
            self.assertEqual(
                entity["confidence"], "LOW"
            )

    def test_duplicate_identifiers(self):

        result = deepcopy(self.result)

        result["fields"]["survey_numbers"] = [
            "456/2", "456/2", "456/2"
        ]

        entities = self.get_entities(result)

        surveys = [
            entity for entity in entities
            if entity["entity_type"] == "SURVEY_NUMBER"
        ]

        self.assertEqual(len(surveys), 1)

    def test_blocked_survey_scalar(self):

        result = deepcopy(self.result)

        result["fields"]["blocked_identifier_fields"] = [
            "survey_number"
        ]

        values = self.get_values(result)

        self.assertNotIn(
            ("SURVEY_NUMBER", "456/2"), values
        )

        self.assertIn(
            ("PLOT_NUMBER", "18"), values
        )

    def test_blocked_survey_plural(self):

        result = deepcopy(self.result)

        result["fields"]["blocked_identifier_fields"] = [
            "survey_numbers"
        ]

        values = self.get_values(result)

        self.assertNotIn(
            ("SURVEY_NUMBER", "456/2"), values
        )

        self.assertIn(
            ("PLOT_NUMBER", "18"), values
        )

    def test_blocked_plot(self):

        result = deepcopy(self.result)

        result["fields"]["blocked_identifier_fields"] = [
            "plot_number"
        ]

        values = self.get_values(result)

        self.assertIn(
            ("SURVEY_NUMBER", "456/2"), values
        )

        self.assertNotIn(
            ("PLOT_NUMBER", "18"), values
        )

    def test_both_identifiers_blocked(self):

        result = deepcopy(self.result)

        result["fields"]["blocked_identifier_fields"] = [
            "survey_number",
            "plot_number"
        ]

        values = self.get_values(result)

        self.assertNotIn(
            ("SURVEY_NUMBER", "456/2"),
            values
        )

        self.assertNotIn(
            ("PLOT_NUMBER", "18"),
            values
        )

        self.assertIn(
            ("LOCATION", "Village: Devanahalli"),
            values
        )

        self.assertIn(
            ("LOCATION", "District: Bengaluru Rural"),
            values
        )

    def test_missing_conflict_information(self):

        result = deepcopy(self.result)

        result["fields"].pop(
            "blocked_identifier_fields", None
        )

        self.assertEqual(
            self.get_entities(result), []
        )

    def test_invalid_conflict_information(self):

        result = deepcopy(self.result)

        result["fields"]["blocked_identifier_fields"] = None

        self.assertEqual(
            self.get_entities(result), []
        )

    def test_unknown_blocked_field(self):

        result = deepcopy(self.result)

        result["fields"]["blocked_identifier_fields"] = [
            "unknown_identifier"
        ]

        self.assertEqual(
            self.get_entities(result), []
        )

    def test_source_text_preserved(self):

        entities = self.get_entities()

        self.assertTrue(entities)

        for entity in entities:

            self.assertTrue(
                entity["source_text"]
            )

            self.assertIn(
                entity["source_text"],
                self.result["raw_text"]
            )

    def test_original_result_not_modified(self):

        original = deepcopy(self.result)

        self.get_entities()

        self.assertEqual(
            self.result, original
        )

    def test_rejected_candidate_not_mapped(self):

        result = deepcopy(self.result)

        result["retain_candidate"] = False

        with self.assertRaises(ValueError):
            self.get_entities(result)


class MultilingualLocationMapperTests(SimpleTestCase):

    def setUp(self):

        self.text = """PUBLIC NOTICE
Survey No 456/2, Plot No 18
Village Devanahalli
District Bengaluru Rural
Raise objections within 14 days."""

        self.result = process_multilingual_notice(
            self.text
        )

    def get_locations(self, result=None):

        entities = build_multilingual_entities(
            self.result if result is None else result
        )

        return [
            entity["value"]
            for entity in entities
            if entity["entity_type"] == "LOCATION"
        ]

    def test_village_mapping(self):

        self.assertIn(
            "Village: Devanahalli",
            self.get_locations()
        )

    def test_multiword_district_mapping(self):

        self.assertIn(
            "District: Bengaluru Rural",
            self.get_locations()
        )

    def test_location_count(self):

        self.assertEqual(
            len(self.get_locations()), 2
        )

    def test_conflicting_village_blocked(self):

        result = deepcopy(self.result)

        result["location_validation"][
            "conflicting_fields"
        ] = ["village"]

        locations = self.get_locations(result)

        self.assertNotIn(
            "Village: Devanahalli",
            locations
        )

        self.assertIn(
            "District: Bengaluru Rural",
            locations
        )

    def test_conflict_status_blocked(self):

        result = deepcopy(self.result)

        result["location_validation"][
            "validations"
        ]["village"]["status"] = "CONFLICT"

        self.assertNotIn(
            "Village: Devanahalli",
            self.get_locations(result)
        )

    def test_ambiguous_location_blocked(self):

        result = deepcopy(self.result)

        result["location_validation"][
            "validations"
        ]["village"][
            "original_source_a_candidates"
        ] = [
            "Devanahalli",
            "Ramanagara"
        ]

        locations = self.get_locations(result)

        self.assertFalse(
            any(
                value.startswith("Village:")
                for value in locations
            )
        )

    def test_duplicate_location_candidates(self):

        result = deepcopy(self.result)

        result["location_validation"][
            "validations"
        ]["village"][
            "original_source_a_candidates"
        ] = [
            "Devanahalli",
            "Devanahalli"
        ]

        locations = self.get_locations(result)

        self.assertEqual(
            locations.count(
                "Village: Devanahalli"
            ),
            1
        )

    def test_missing_location_validation(self):

        result = deepcopy(self.result)

        result["location_validation"] = None

        self.assertEqual(
            self.get_locations(result), []
        )

    def test_missing_conflict_information(self):

        result = deepcopy(self.result)

        result["location_validation"].pop(
            "conflicting_fields", None
        )

        self.assertEqual(
            self.get_locations(result), []
        )

    def test_unvalidated_basic_location_not_used(self):

        result = deepcopy(self.result)

        result["fields"]["village"] = "Wrong Village"

        locations = self.get_locations(result)

        self.assertNotIn(
            "Village: Wrong Village",
            locations
        )

        self.assertIn(
            "Village: Devanahalli",
            locations
        )

    def test_location_confidence_low(self):

        entities = build_multilingual_entities(
            self.result
        )

        locations = [
            entity for entity in entities
            if entity["entity_type"] == "LOCATION"
        ]

        self.assertTrue(locations)

        for entity in locations:

            self.assertEqual(
                entity["confidence"], "LOW"
            )


class MultilingualDeadlineMapperTests(SimpleTestCase):

    def setUp(self):

        self.text = """PUBLIC NOTICE
Survey No 456/2, Plot No 18
Village Devanahalli
District Bengaluru Rural
Raise objections within 14 days."""

        self.result = process_multilingual_notice(
            self.text
        )

    def get_deadlines(self, result=None):

        entities = build_multilingual_entities(
            self.result if result is None else result
        )

        return [
            entity for entity in entities
            if entity["entity_type"] == "OBJECTION_DEADLINE"
        ]

    def test_deadline_mapping(self):

        deadlines = self.get_deadlines()

        self.assertEqual(len(deadlines), 1)

        self.assertEqual(
            deadlines[0]["value"],
            "14 days"
        )

    def test_deadline_confidence_low(self):

        deadlines = self.get_deadlines()

        self.assertEqual(
            deadlines[0]["confidence"],
            "LOW"
        )

    def test_deadline_source_evidence(self):

        deadlines = self.get_deadlines()

        self.assertEqual(
            deadlines[0]["source_text"],
            "Raise objections within 14 days."
        )

    def test_conflicting_deadline_blocked(self):

        result = deepcopy(self.result)

        result["deadline_validation"][
            "status"
        ] = "CONFLICT"

        self.assertEqual(
            self.get_deadlines(result), []
        )

    def test_missing_deadline_validation(self):

        result = deepcopy(self.result)

        result["deadline_validation"] = None

        self.assertEqual(
            self.get_deadlines(result), []
        )

    def test_multiple_deadline_candidates_blocked(self):

        result = deepcopy(self.result)

        primary = result[
            "deadline_validation"
        ]["primary"]

        second = deepcopy(
            primary["deadline_candidates"][0]
        )

        second["deadline_value"] = 30

        primary["deadline_candidates"].append(
            second
        )

        primary["candidate_count"] = 2

        self.assertEqual(
            self.get_deadlines(result), []
        )

    def test_invalid_deadline_value(self):

        for value in [0, -14, None, True, "14"]:

            with self.subTest(value=value):

                result = deepcopy(self.result)

                candidate = result[
                    "deadline_validation"
                ]["primary"]["deadline_candidates"][0]

                candidate["deadline_value"] = value

                self.assertEqual(
                    self.get_deadlines(result), []
                )

    def test_invalid_deadline_unit(self):

        result = deepcopy(self.result)

        candidate = result[
            "deadline_validation"
        ]["primary"]["deadline_candidates"][0]

        candidate["deadline_unit"] = "UNKNOWN"

        self.assertEqual(
            self.get_deadlines(result), []
        )

    def test_non_objection_deadline_blocked(self):

        result = deepcopy(self.result)

        candidate = result[
            "deadline_validation"
        ]["primary"]["deadline_candidates"][0]

        candidate["deadline_role"] = "UNKNOWN"

        self.assertEqual(
            self.get_deadlines(result), []
        )

    def test_unvalidated_basic_deadline_not_used(self):

        result = deepcopy(self.result)

        result["fields"]["response_deadline"] = "99"

        deadlines = self.get_deadlines(result)

        self.assertEqual(
            deadlines[0]["value"],
            "14 days"
        )

    def test_missing_source_evidence(self):

        result = deepcopy(self.result)

        candidate = result[
            "deadline_validation"
        ]["primary"]["deadline_candidates"][0]

        candidate["source_text"] = ""

        self.assertEqual(
            self.get_deadlines(result), []
        )

    def test_alert_eligible_candidate_blocked(self):

        result = deepcopy(self.result)

        candidate = result[
            "deadline_validation"
        ]["primary"]["deadline_candidates"][0]

        candidate["eligible_for_alert"] = True

        self.assertEqual(
            self.get_deadlines(result), []
        )

    def test_calendar_deadline_not_invented(self):

        deadlines = self.get_deadlines()

        self.assertEqual(
            deadlines[0]["value"],
            "14 days"
        )

        self.assertIsNone(
            self.result["deadline_validation"][
                "calculated_deadline"
            ]
        )


from django.test import TestCase
from django.db import transaction

from notices.models import Notice, NoticeEntity

from notices.services.multilingual_entity_persistence import (
    save_multilingual_notice_entities,
)


class MultilingualDatabasePersistenceTests(TestCase):

    def setUp(self):

        self.text = """PUBLIC NOTICE
Survey No 456/2, Plot No 18
Village Devanahalli
District Bengaluru Rural
Raise objections within 14 days."""

        self.result = process_multilingual_notice(
            self.text
        )

        self.notice = Notice.objects.create(
            title="PUBLIC NOTICE",
            notice_text=self.text,
            confidence=Notice.Confidence.LOW,
            status=Notice.Status.NEEDS_REVIEW,
        )

    def save_entities(self):

        return save_multilingual_notice_entities(
            self.notice,
            self.result
        )

    def test_database_persistence(self):

        created = self.save_entities()

        self.assertEqual(created, 5)

        self.assertEqual(
            NoticeEntity.objects.filter(
                notice=self.notice
            ).count(),
            5
        )

    def test_stored_entity_values(self):

        self.save_entities()

        values = set(
            NoticeEntity.objects.filter(
                notice=self.notice
            ).values_list(
                "entity_type",
                "value"
            )
        )

        expected = {
            ("SURVEY_NUMBER", "456/2"),
            ("PLOT_NUMBER", "18"),
            ("LOCATION", "Village: Devanahalli"),
            ("LOCATION", "District: Bengaluru Rural"),
            ("OBJECTION_DEADLINE", "14 days"),
        }

        self.assertEqual(values, expected)

    def test_duplicate_prevention(self):

        self.assertEqual(
            self.save_entities(), 5
        )

        self.assertEqual(
            self.save_entities(), 0
        )

        self.assertEqual(
            self.notice.entities.count(), 5
        )

    def test_all_entities_low_confidence(self):

        self.save_entities()

        for entity in self.notice.entities.all():

            self.assertEqual(
                entity.confidence,
                Notice.Confidence.LOW
            )

    def test_notice_remains_needs_review(self):

        self.save_entities()

        self.notice.refresh_from_db()

        self.assertEqual(
            self.notice.status,
            Notice.Status.NEEDS_REVIEW
        )

    def test_approved_notice_protected(self):

        Notice.objects.filter(
            pk=self.notice.pk
        ).update(
            status=Notice.Status.APPROVED
        )

        self.assertEqual(
            self.save_entities(), 0
        )

        self.assertEqual(
            self.notice.entities.count(), 0
        )

    def test_rejected_notice_protected(self):

        Notice.objects.filter(
            pk=self.notice.pk
        ).update(
            status=Notice.Status.REJECTED
        )

        self.assertEqual(
            self.save_entities(), 0
        )

        self.assertEqual(
            self.notice.entities.count(), 0
        )

    def test_existing_entity_preserved(self):

        existing = NoticeEntity.objects.create(
            notice=self.notice,
            entity_type="SURVEY_NUMBER",
            value="456/2",
            confidence=Notice.Confidence.HIGH,
            source_text="Existing evidence",
        )

        self.assertEqual(
            self.save_entities(), 4
        )

        existing.refresh_from_db()

        self.assertEqual(
            existing.confidence,
            Notice.Confidence.HIGH
        )

        self.assertEqual(
            existing.source_text,
            "Existing evidence"
        )

        self.assertEqual(
            self.notice.entities.count(), 5
        )

    def test_transaction_rollback(self):

        with transaction.atomic():

            self.assertEqual(
                self.save_entities(), 5
            )

            self.assertEqual(
                self.notice.entities.count(), 5
            )

            transaction.set_rollback(True)

        self.assertEqual(
            self.notice.entities.count(), 0
        )

    def test_unsaved_notice_rejected(self):

        notice = Notice(
            title="Unsaved notice"
        )

        with self.assertRaises(ValueError):

            save_multilingual_notice_entities(
                notice,
                self.result
            )

    def test_invalid_candidate_not_persisted(self):

        result = deepcopy(self.result)

        result["eligible_for_alert"] = True

        with self.assertRaises(ValueError):

            save_multilingual_notice_entities(
                self.notice,
                result
            )

        self.assertEqual(
            self.notice.entities.count(), 0
        )

    def test_deadline_evidence_persisted(self):

        self.save_entities()

        entity = self.notice.entities.get(
            entity_type="OBJECTION_DEADLINE"
        )

        self.assertEqual(
            entity.source_text,
            "Raise objections within 14 days."
        )


class MultilingualFieldBlockingTests(SimpleTestCase):

    def setUp(self):

        self.result = process_multilingual_notice(
            """PUBLIC NOTICE
Survey No 456/2, Plot No 18
Village Devanahalli
District Bengaluru Rural
Raise objections within 14 days."""
        )

    def get_entities(self, blocked_fields):

        result = deepcopy(self.result)

        result["fields"]["blocked_identifier_fields"] = (
            blocked_fields
        )

        return build_multilingual_entities(result)

    def get_values(self, blocked_fields):

        return {
            (entity["entity_type"], entity["value"])
            for entity in self.get_entities(blocked_fields)
        }

    def test_property_area_conflict_preserves_identifiers(self):

        values = self.get_values(["property_area"])

        self.assertIn(
            ("SURVEY_NUMBER", "456/2"), values
        )

        self.assertIn(
            ("PLOT_NUMBER", "18"), values
        )

    def test_deadline_conflict_preserves_identifiers(self):

        values = self.get_values(["response_deadline"])

        self.assertIn(
            ("SURVEY_NUMBER", "456/2"), values
        )

        self.assertIn(
            ("PLOT_NUMBER", "18"), values
        )

    def test_blocked_deadline_not_mapped(self):

        entities = self.get_entities(
            ["response_deadline"]
        )

        self.assertFalse(
            any(
                entity["entity_type"] == "OBJECTION_DEADLINE"
                for entity in entities
            )
        )

    def test_assessment_conflict_preserves_identifiers(self):

        values = self.get_values(
            ["assessment_numbers"]
        )

        self.assertIn(
            ("SURVEY_NUMBER", "456/2"), values
        )

        self.assertIn(
            ("PLOT_NUMBER", "18"), values
        )

    def test_registration_conflict_preserves_identifiers(self):

        values = self.get_values(
            ["registration_numbers"]
        )

        self.assertIn(
            ("SURVEY_NUMBER", "456/2"), values
        )

        self.assertIn(
            ("PLOT_NUMBER", "18"), values
        )

    def test_multiple_conflicts_are_field_specific(self):

        values = self.get_values([
            "survey_numbers",
            "response_deadline",
            "property_area",
            "assessment_numbers",
            "registration_numbers",
        ])

        self.assertNotIn(
            ("SURVEY_NUMBER", "456/2"), values
        )

        self.assertNotIn(
            ("OBJECTION_DEADLINE", "14 days"), values
        )

        self.assertIn(
            ("PLOT_NUMBER", "18"), values
        )

    def test_unknown_field_still_fails_closed(self):

        entities = self.get_entities([
            "property_area",
            "unknown_validation_field",
        ])

        self.assertEqual(entities, [])

    def test_preserved_entities_remain_low_confidence(self):

        entities = self.get_entities([
            "property_area",
            "assessment_numbers",
            "registration_numbers",
        ])

        self.assertGreater(len(entities), 0)

        self.assertTrue(
            all(
                entity["confidence"] == "LOW"
                for entity in entities
            )
        )
