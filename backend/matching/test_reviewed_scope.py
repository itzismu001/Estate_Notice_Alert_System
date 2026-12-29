"""Regression coverage for bounded, reviewed matching evidence."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from matching.services.notice_entity_adapter import convert_location
from matching.services.property_comparison import compare_property_to_candidates
from matching.services.match_scoring import calculate_match_score
from matching.services.reviewed_scope import derive_reviewed_scope
from matching.services.schedule_matching import evaluate_property_schedules
from test_files.regression_tests.test_candidate_options import result_for, NUMBERS
from notices.services.candidate_options import candidate_options


def location_value(value):
    return {
        "status": "CONSISTENT_UNVERIFIED",
        "original_source_a_candidates": [value],
        "original_source_b_candidates": [value],
    }


def fixture(kind):
    result = result_for(kind)
    location = result["location_validation"]
    location["secondary_available"] = True
    if kind == "site":
        for field, value in {
            "layout": "HSR", "taluk": "Bengaluru South",
            "property_address": "HSR Layout, Sector 2",
        }.items():
            location["validations"][field] = location_value(value)
        location["primary_result"]["association_method"] = "EXPLICIT_PROPERTY_SECTION"
        location["secondary_result"]["association_method"] = "EXPLICIT_PROPERTY_SECTION"
    else:
        group = location["primary_result"]["survey_location_groups"][0]
        group["taluk_candidates"] = ["Belur"]
        group["district_candidates"] = ["Hassan"]
        location["validations"]["taluk"] = location_value("Belur")
        location["validations"]["district"] = location_value("Hassan")

    rows = []
    changes = []
    for index, option in enumerate(candidate_options(result, []), 1):
        rows.append({
            "id": index, "entity_type": option["entity_type"],
            "value": option["value"], "source_text": option["source_text"],
            "confidence": "LOW",
        })
        changes.append({
            "entity_id": index, "entity_type": option["entity_type"],
            "value": option["value"], "context": option["context"],
            "evidence_id": 7, "evidence_hash": "test-hash",
            "operation": "ADDED_UNVERIFIED",
        })
    fields = (
        [("LOCATION", "Taluk: Bengaluru South"), ("PROPERTY_ADDRESS", "HSR Layout, Sector 2")]
        if kind == "site" else [
            ("LOCATION", "Village: Channapura"), ("LOCATION", "Taluk: Belur"),
            ("LOCATION", "District: Hassan"),
        ]
    )
    for entity_type, value in fields:
        rows.append({
            "id": len(rows) + 1, "entity_type": entity_type,
            "value": value, "source_text": value, "confidence": "LOW",
        })
    reviews = [{
        "operation": "OCR_CANDIDATE_SELECTION", "verified": False,
        "eligible_for_alert": False, "requires_property_verification": True,
        "candidates": changes,
    }]
    return result, rows, reviews


def scope(result, rows, reviews):
    return derive_reviewed_scope(result, rows, reviews, 7, "test-hash")


def compare(numbers, group=None, village="Channapura"):
    prop = SimpleNamespace(
        pk=1, company_id=1, property_code="TEST",
        identifiers=SimpleNamespace(all=lambda: [
            SimpleNamespace(pk=1, identifier_type="SURVEY", value=n, hissa_number="")
            for n in numbers
        ]),
        village=village, district="Hassan", taluk="Belur",
    )
    data = {
        "notice_id": 1,
        "identifiers": [
            {"entity_id": i, "identifier_type": "SURVEY", "normalized_value": n,
             "original_value": n, "confidence": "LOW", "source_text": "Synthetic"}
            for i, n in enumerate(NUMBERS, 1)
        ],
        "locations": {
            field: [{"original_value": value, "normalized_value": value.casefold()}]
            for field, value in (("village", "Channapura"), ("district", "Hassan"), ("taluk", "Belur"))
        },
    }
    if group:
        data["reviewed_survey_group"] = group
    return compare_property_to_candidates(prop, data)


class ReviewedScopeTests(unittest.TestCase):
    def test_verified_subject_layout(self):
        result, rows, reviews = fixture("site")
        selected = scope(result, rows, reviews)
        self.assertEqual(selected["layout"]["value"], "HSR")
        row = SimpleNamespace(pk=3, notice=object(), entity_type="PROPERTY_ADDRESS",
                              confidence="LOW", source_text="HSR Layout, Sector 2")
        with patch("matching.services.reviewed_scope.load_reviewed_scope", return_value=selected):
            self.assertEqual(convert_location(row)["field"], "locality")
            self.assertEqual(convert_location(row)["original_value"], "HSR")

    def test_layout_not_from_party_address(self):
        result, rows, reviews = fixture("site")
        rows[-1]["value"] = "Unrelated residential address"
        self.assertEqual(scope(result, rows, reviews), {})

    def test_layout_requires_agreement(self):
        result, rows, reviews = fixture("site")
        result["location_validation"]["validations"]["layout"]["status"] = "CONFLICT"
        self.assertEqual(scope(result, rows, reviews), {})

    def test_layout_requires_explicit_subject_scope(self):
        result, rows, reviews = fixture("site")
        result["location_validation"]["secondary_result"]["association_method"] = "UNKNOWN"
        self.assertEqual(scope(result, rows, reviews), {})

    def test_group_complete_and_bound_to_evidence(self):
        result, rows, reviews = fixture("survey")
        self.assertEqual(len(scope(result, rows, reviews)["survey_group"]["entity_ids"]), 7)
        self.assertEqual(scope(result, rows, []), {})
        self.assertEqual(derive_reviewed_scope(result, rows, reviews, 8, "test-hash"), {})

    def test_group_changed_source_or_missing_member(self):
        result, rows, reviews = fixture("survey")
        self.assertEqual(scope(result, rows[1:], reviews), {})
        rows[0]["source_text"] = "Changed"
        self.assertEqual(scope(result, rows, reviews), {})

    def test_group_location_must_be_agreed(self):
        result, rows, reviews = fixture("survey")
        rows[-1]["value"] = "District: Other"
        self.assertEqual(scope(result, rows, reviews), {})

    def test_group_membership_not_ambiguity(self):
        result, rows, reviews = fixture("survey")
        group = scope(result, rows, reviews)["survey_group"]
        answer = compare(["22"], group)
        self.assertEqual(answer["decision"], "STRONG")
        self.assertEqual(len(answer["other_group_survey_identifiers"]), 6)
        self.assertEqual(answer["conflicting_identifiers"], [])
        score = calculate_match_score(answer)
        self.assertEqual(score["priority"], "STANDARD_REVIEW")
        self.assertFalse(score["automatic_alert_allowed"])

    def test_wrong_village_remains_conflict(self):
        result, rows, reviews = fixture("survey")
        answer = compare(["22"], scope(result, rows, reviews)["survey_group"], village="Other")
        self.assertEqual(answer["decision"], "CONFLICT")
        self.assertEqual(calculate_match_score(answer)["priority"], "CONFLICT_REVIEW")

    def test_no_matching_member(self):
        result, rows, reviews = fixture("survey")
        answer = compare(["999"], scope(result, rows, reviews)["survey_group"])
        self.assertEqual(answer["decision"], "NO_MATCH")
        self.assertEqual(calculate_match_score(answer)["match_score"], 0)

    def test_unreviewed_or_multi_registered_group_stays_ambiguous(self):
        result, rows, reviews = fixture("survey")
        self.assertEqual(compare(["22"])["decision"], "AMBIGUOUS")
        self.assertEqual(compare(["22", "23"], scope(result, rows, reviews)["survey_group"])["decision"], "AMBIGUOUS")

    def test_split_schedule_does_not_receive_group_hint(self):
        result, rows, reviews = fixture("survey")
        group = scope(result, rows, reviews)
        entities = [SimpleNamespace(pk=r["id"], notice_id=1, **{
            key: val for key, val in r.items() if key != "id"
        }) for r in rows]
        notice = SimpleNamespace(pk=1, status="APPROVED",
                                 entities=SimpleNamespace(all=lambda: entities))
        prop = SimpleNamespace(pk=1, company_id=1, property_code="TEST",
                               identifiers=SimpleNamespace(all=lambda: [
                                   SimpleNamespace(pk=1, identifier_type="SURVEY",
                                                   value="22", hissa_number="")
                               ]), village="Channapura", taluk="Belur", district="Hassan")
        links = [(e.pk, "OTHER" if e.pk == 7 else "MAIN") for e in entities]
        with patch("matching.services.reviewed_scope.load_reviewed_scope", return_value=group):
            answer = evaluate_property_schedules(
                registered_property=prop, notice=notice, verified_associations=links, aliases={}
            )
        main = next(x for x in answer["schedules"] if x["schedule_key"] == "MAIN")
        self.assertEqual(main["comparison"]["decision"], "AMBIGUOUS")
