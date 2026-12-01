from copy import deepcopy
from unittest.mock import patch

from django.test import SimpleTestCase

from notices.services.party_ocr_validator import (
    safety_flags,
    validate_party_candidates,
)

from notices.services.party_address_persistence import (
    build_party_entities,
    build_property_address_entities,
)

from notices.services.multilingual_entity_persistence import (
    build_multilingual_entities,
)


class PartyAddressPersistenceTests(SimpleTestCase):

    def party(self, name="Ramesh Kumar", role="OWNER"):

        return {
            "name": name,
            "role": role,
            "language": "English",
            "court_entry_numbers": [],
            "original_candidate": {
                "source_text": f"{role}: {name}",
            },
            **safety_flags(),
        }

    def result(self, primary, secondary=None):

        return {
            "raw_text": "Original property notice",
            "party_validation": {
                "party_validation": validate_party_candidates(
                    primary,
                    secondary,
                ),
                **safety_flags(),
            },
        }

    def test_owner_candidate(self):

        result = self.result([self.party()])

        entities = build_party_entities(result)

        self.assertEqual(len(entities), 1)
        self.assertEqual(entities[0]["entity_type"], "OWNER")
        self.assertEqual(entities[0]["value"], "Ramesh Kumar")

    def test_legal_heir_candidate(self):

        result = self.result([
            self.party(role="LEGAL_HEIR")
        ])

        entities = build_party_entities(result)

        self.assertEqual(
            entities[0]["entity_type"],
            "LEGAL_HEIR",
        )

    def test_advocate_candidate(self):

        result = self.result([
            self.party(role="ADVOCATE")
        ])

        entities = build_party_entities(result)

        self.assertEqual(
            entities[0]["entity_type"],
            "ADVOCATE",
        )

    def test_claimant_not_owner(self):

        result = self.result([
            self.party(role="CLAIMANT")
        ])

        self.assertEqual(
            build_party_entities(result),
            [],
        )

    def test_unmapped_roles(self):

        for role in [
            "BORROWER",
            "GUARANTOR",
            "PURCHASER",
            "LEGAL_REPRESENTATIVE",
            "RESPONDENT",
            "PETITIONER",
        ]:

            with self.subTest(role=role):

                result = self.result([
                    self.party(role=role)
                ])

                self.assertEqual(
                    build_party_entities(result),
                    [],
                )

    def test_duplicate_party(self):

        result = self.result([
            self.party(),
            self.party(),
        ])

        self.assertEqual(
            len(build_party_entities(result)),
            1,
        )

    def test_consistent_dual_ocr(self):

        result = self.result(
            [self.party()],
            [self.party()],
        )

        self.assertEqual(
            len(build_party_entities(result)),
            1,
        )

    def test_name_variation_blocked(self):

        result = self.result(
            [self.party("Ramesh Kumar")],
            [self.party("Ramesh Kumaar")],
        )

        self.assertEqual(
            build_party_entities(result),
            [],
        )

    def test_role_conflict_blocked(self):

        result = self.result(
            [self.party(role="OWNER")],
            [self.party(role="CLAIMANT")],
        )

        self.assertEqual(
            build_party_entities(result),
            [],
        )

    def test_multiple_roles_blocked(self):

        result = self.result([
            self.party(role="OWNER"),
            self.party(role="ADVOCATE"),
        ])

        self.assertEqual(
            build_party_entities(result),
            [],
        )

    def test_secondary_only_blocked(self):

        result = self.result(
            [],
            [self.party()],
        )

        self.assertEqual(
            build_party_entities(result),
            [],
        )

    def test_primary_only_blocked(self):

        result = self.result(
            [self.party()],
            [],
        )

        self.assertEqual(
            build_party_entities(result),
            [],
        )

    def test_missing_validation(self):

        self.assertEqual(
            build_party_entities({}),
            [],
        )

    def test_missing_conflict_information(self):

        result = self.result([self.party()])

        del result["party_validation"][
            "party_validation"
        ]["role_differences"]

        self.assertEqual(
            build_party_entities(result),
            [],
        )

    def test_unsafe_candidate_blocked(self):

        result = self.result([self.party()])

        comparison = result["party_validation"][
            "party_validation"
        ]["comparisons"][0]

        comparison["verified"] = True

        self.assertEqual(
            build_party_entities(result),
            [],
        )

    def test_kannada_name_preserved(self):

        result = self.result([
            self.party("ರಮೇಶ್ ಕುಮಾರ್")
        ])

        entities = build_party_entities(result)

        self.assertEqual(
            entities[0]["value"],
            "ರಮೇಶ್ ಕುಮಾರ್",
        )

    def address(self, value="Jayanagar 4th Block"):

        return {
            "property_address_candidates": [value],
            "address_evidence": [{
                "address": value,
                "method": "EXPLICIT_ADDRESS",
                "source_text": f"Property situated at {value}",
                "verified": False,
            }],
            "verified": False,
            "requires_review": True,
            "eligible_for_alert": False,
        }

    def address_result(self):

        return {
            "raw_text": "Primary notice text",
            "secondary_raw_text": "Secondary notice text",
        }

    @patch(
        "notices.services.party_address_persistence."
        "extract_property_address_candidates"
    )
    def test_consistent_address(self, extractor):

        extractor.return_value = self.address()

        entities = build_property_address_entities(
            self.address_result()
        )

        self.assertEqual(len(entities), 1)

        self.assertEqual(
            entities[0]["entity_type"],
            "PROPERTY_ADDRESS",
        )

    @patch(
        "notices.services.party_address_persistence."
        "extract_property_address_candidates"
    )
    def test_conflicting_address(self, extractor):

        extractor.side_effect = [
            self.address("Jayanagar 4th Block"),
            self.address("Jayanagar 5th Block"),
        ]

        self.assertEqual(
            build_property_address_entities(
                self.address_result()
            ),
            [],
        )

    @patch(
        "notices.services.party_address_persistence."
        "extract_property_address_candidates"
    )
    def test_ambiguous_address(self, extractor):

        address = self.address()

        address["property_address_candidates"].append(
            "JP Nagar 2nd Phase"
        )

        extractor.return_value = address

        self.assertEqual(
            build_property_address_entities(
                self.address_result()
            ),
            [],
        )

    @patch(
        "notices.services.party_address_persistence."
        "extract_property_address_candidates"
    )
    def test_missing_secondary_address(self, extractor):

        extractor.return_value = self.address()

        result = self.address_result()
        result["secondary_raw_text"] = None

        self.assertEqual(
            build_property_address_entities(result),
            [],
        )

    @patch(
        "notices.services.party_address_persistence."
        "extract_property_address_candidates"
    )
    def test_missing_address_evidence(self, extractor):

        address = self.address()

        address["address_evidence"] = []

        extractor.return_value = address

        self.assertEqual(
            build_property_address_entities(
                self.address_result()
            ),
            [],
        )

    @patch(
        "notices.services.multilingual_entity_persistence."
        "validate_evidence_payload"
    )
    def test_mapper_integration(self, validator):

        result = self.result([self.party()])

        result["fields"] = {
            "blocked_identifier_fields": [],
            "survey_numbers": ["123/4"],
        }

        entities = build_multilingual_entities(result)

        entity_types = {
            item["entity_type"]
            for item in entities
        }

        self.assertIn("OWNER", entity_types)
        self.assertIn("SURVEY_NUMBER", entity_types)

        for entity in entities:

            self.assertEqual(
                entity["confidence"],
                "LOW",
            )


class AddressBoundaryCleaningTests(SimpleTestCase):

    def clean(self, value):

        from notices.services.party_address_persistence import (
            clean_address_boundary,
        )

        return clean_address_boundary(value)

    def test_trailing_and(self):

        self.assertEqual(
            self.clean("Anjanapura Layout, Bengaluru and"),
            "Anjanapura Layout, Bengaluru",
        )

    def test_trailing_which_is(self):

        self.assertEqual(
            self.clean("Bangalore East Taluk, which is"),
            "Bangalore East Taluk",
        )

    def test_trailing_comma_and(self):

        self.assertEqual(
            self.clean("Bengaluru, and"),
            "Bengaluru",
        )

    def test_legal_narrative_removed(self):

        self.assertEqual(
            self.clean(
                "Kothnur Village, Bangalore, "
                "affirms that Original Sale Deed dated "
                "08.12.1999"
            ),
            "Kothnur Village, Bangalore",
        )

    def test_valid_address_preserved(self):

        address = (
            "RAMASAGARA VILLAGE, ATTIBELE HOBLI, "
            "ANEKAL TALUK, BENGALURU URBAN DISTRICT"
        )

        self.assertEqual(
            self.clean(address),
            address,
        )

    def test_kannada_address_preserved(self):

        address = "ಬಿನ್ನಮಂಗಲ, 2ನೇ ಹಂತ (17ನೇ ಡಿ ಕ್ರಾಸ್)"

        self.assertEqual(
            self.clean(address),
            address,
        )

    def test_internal_conjunction_preserved(self):

        address = "Industrial and Residential Layout"

        self.assertEqual(
            self.clean(address),
            address,
        )

    def test_no_automatic_ocr_correction(self):

        address = "Gandragolipura Village, adure Hobli"

        self.assertEqual(
            self.clean(address),
            address,
        )
