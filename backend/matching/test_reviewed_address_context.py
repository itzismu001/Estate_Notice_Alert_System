"""Verified address context does not replace structured property evidence."""
from types import SimpleNamespace
from unittest import TestCase as PureTestCase

from django.contrib.auth import get_user_model
from django.test import TestCase

from companies.models import Company
from matching.models import PropertyMatch, PropertyMatchEvidence
from matching.services.reviewed_address_context import address_context
from matching.services.verified_associations import (
    record_review, review_snapshot,
)
from monitoring.models import CompanyAlert
from monitoring.services.matching_persistence import persist_monitoring_candidate
from notices.models import Notice, NoticeEntity
from notifications.models import CompanyAlertDelivery
from properties.models import Property, PropertyIdentifier


ADDRESS = ('Plot 99, in the layout known and called as “SYNTHETIC RESIDENTIAL”, '
           'Demo Locality, Demo Town, Demo Taluk, Demo District')
TEXT = 'SYNTHETIC TEST ONLY. Property schedule: ' + ADDRESS + '.'
LINKS_KEY = "SYNTHETIC-PROPERTY"


class AddressContextParserTests(PureTestCase):
    def context(self, *, locality="Demo Locality", village="",
                value=ADDRESS, text=TEXT):
        return address_context(
            SimpleNamespace(pk=1, value=value),
            SimpleNamespace(notice_text=text),
            SimpleNamespace(locality=locality, village=village),
        )

    def test_exact_layout_and_locality(self):
        self.assertEqual(self.context()["registered_field"], "locality")
        self.assertIsNotNone(self.context(locality="Synthetic Residential"))
        self.assertIsNotNone(self.context(locality="", village="Demo Locality"))

    def test_partial_and_unrelated_names_are_not_matches(self):
        self.assertIsNone(self.context(locality="Demo"))
        self.assertIsNone(self.context(locality="Other Locality"))
        self.assertIsNone(self.context(locality="Demo Taluk"))
        self.assertIsNone(self.context(locality="Synthetic Residential Extension"))

    def test_address_must_be_named_and_supported_in_notice(self):
        self.assertIsNone(self.context(text="Unrelated notice"))
        self.assertIsNone(self.context(value="Demo Locality, Demo Town"))
        self.assertIsNone(self.context(text=TEXT + " Another " + TEXT))
        self.assertIsNone(self.context(text=TEXT.replace("Demo Locality", "Other Locality")))


class VerifiedAddressContextTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user(
            username="reviewed_address_owner", is_superuser=True, is_staff=True,
        )
        cls.company = Company.objects.create(
            company_code="ADDRCONTEXT01", name="Synthetic Address Test Company",
            contact_person="Test Manager", email="address@example.com",
            phone="+12025550101", address="Synthetic Test Address",
            city="Demo Town", postal_code="560001", status="ACTIVE",
        )
        cls.prop = Property.objects.create(
            company=cls.company, property_code="ADDRPROP01",
            project_name="Synthetic Property", property_type="RESIDENTIAL",
            current_owner="Demo Owner", state="Karnataka",
            district="Demo District", taluk="Demo Taluk", hobli="Demo Hobli",
            locality="Demo Locality", monitoring_status="ACTIVE",
        )
        for kind, value in [("SURVEY", "42/1"), ("KHATA", "11397/42/1/98"), ("PID", "43-537-695")]:
            PropertyIdentifier.objects.create(
                property=cls.prop, identifier_type=kind, value=value,
            )
        cls.notice = Notice.objects.create(
            title="Synthetic address notice", notice_type="GENERAL_PROPERTY_NOTICE",
            notice_text=TEXT, confidence="LOW", status="APPROVED",
        )
        cls.entities = [
            NoticeEntity.objects.create(
                notice=cls.notice, entity_type=kind, value=value,
                source_text=value, confidence="LOW",
            )
            for kind, value in [
                ("SURVEY_NUMBER", "42/1"),
                ("PROPERTY_NUMBER", "Khata No. 11397/42/1/98"),
                ("PROPERTY_NUMBER", "PID No. 43-537-695"),
                ("LOCATION", "District: Demo District"),
                ("LOCATION", "Taluk: Demo Taluk"),
                ("LOCATION", "Hobli: Demo Hobli"),
                ("PROPERTY_ADDRESS", ADDRESS),
            ]
        ]

    def verify(self):
        snapshot = review_snapshot(notice_id=self.notice.pk, reviewer=self.owner)
        record_review(
            notice_id=self.notice.pk, reviewer=self.owner,
            expected_digest=snapshot["digest"], expected_revision=snapshot["revision"],
            decision="VERIFIED",
            assignments=[(row.pk, LINKS_KEY) for row in self.entities],
            reason="Checked fictional address schedule fixture.",
        )

    def run_matching(self):
        return persist_monitoring_candidate(property=self.prop, notice=self.notice)

    def test_verified_address_creates_pending_not_strong(self):
        self.verify()
        result = self.run_matching()
        self.assertEqual(result["status"], "CREATED", result)
        self.assertFalse(result["automatic_alert_allowed"])
        match = PropertyMatch.objects.get()
        self.assertEqual(match.review_status, "PENDING_REVIEW")
        self.assertEqual(match.match_level, "POTENTIAL")
        self.assertLessEqual(match.match_score, 69)
        evidence = match.evidence.get(field_name="PROPERTY_ADDRESS")
        self.assertEqual(evidence.notice_entity_id, self.entities[-1].pk)
        self.assertEqual(evidence.comparison_status, "PARTIAL")
        self.assertEqual(evidence.extracted_value, ADDRESS)
        self.assertTrue(PropertyMatchEvidence.objects.filter(match=match, field_name="PID").exists())
        self.assertEqual(CompanyAlert.objects.count(), 0)
        self.assertEqual(CompanyAlertDelivery.objects.count(), 0)

    def test_no_review_no_match(self):
        self.assertEqual(self.run_matching()["status"], "MANUAL_REVIEW")
        self.assertFalse(PropertyMatch.objects.exists())

    def test_stale_review_no_match(self):
        self.verify()
        NoticeEntity.objects.filter(pk=self.entities[-1].pk).update(value="Changed")
        self.assertEqual(self.run_matching()["status"], "MANUAL_REVIEW")
        self.assertFalse(PropertyMatch.objects.exists())

    def test_wrong_locality_no_match(self):
        self.verify()
        Property.objects.filter(pk=self.prop.pk).update(locality="Other Locality")
        self.prop.refresh_from_db()
        self.assertEqual(self.run_matching()["status"], "MANUAL_REVIEW")
        self.assertFalse(PropertyMatch.objects.exists())

    def test_conflicting_district_no_match(self):
        self.verify()
        Property.objects.filter(pk=self.prop.pk).update(district="Other District")
        self.prop.refresh_from_db()
        self.assertEqual(self.run_matching()["status"], "MANUAL_REVIEW")
        self.assertFalse(PropertyMatch.objects.exists())

    def test_wrong_pid_no_match(self):
        self.verify()
        PropertyIdentifier.objects.filter(property=self.prop, identifier_type="PID").update(value="43-537-999")
        self.assertEqual(self.run_matching()["status"], "MANUAL_REVIEW")
        self.assertFalse(PropertyMatch.objects.exists())

    def test_no_identifier_shortcut(self):
        self.verify()
        PropertyIdentifier.objects.filter(property=self.prop).exclude(identifier_type="PID").delete()
        self.assertEqual(self.run_matching()["status"], "MANUAL_REVIEW")
        self.assertFalse(PropertyMatch.objects.exists())
