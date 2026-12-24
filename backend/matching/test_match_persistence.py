from unittest.mock import patch

from django.test import TestCase

from companies.models import Company
from properties.models import Property, PropertyIdentifier
from notices.models import Notice, NoticeEntity
from matching.models import PropertyMatch, PropertyMatchEvidence
from matching.services.match_persistence import persist_property_match


class MatchPersistenceTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            name="Fixture Builders", company_code="TEST01", contact_person="Tester",
            email="tester@example.org", phone="9999999999", address="Test Road",
            city="Bengaluru", postal_code="560001", status="ACTIVE",
        )
        self.prop = Property.objects.create(
            company=self.company, property_code="TEST01", project_name="Example",
            property_type="RESIDENTIAL", current_owner="Fixture Builders",
            state="Karnataka", district="Bengaluru Urban", taluk="Bengaluru North",
            village="Mallathahalli", monitoring_status="ACTIVE",
        )
        self.identifier = PropertyIdentifier.objects.create(
            property=self.prop, identifier_type="SURVEY", value="24", hissa_number="2",
        )
        self.notice = Notice.objects.create(status="APPROVED", title="Fixture")
        self.rows = [
            NoticeEntity.objects.create(notice=self.notice, entity_type=kind,
                                        value=value, source_text=value, confidence="LOW")
            for kind, value in [
                ("SURVEY_NUMBER", "೨೪/೨"), ("LOCATION", "Village: ಮಲ್ಲತ್ತಹಳ್ಳಿ"),
                ("LOCATION", "Taluk: Bengaluru North"),
            ]
        ]
        self.links = [(e.pk, "A") for e in self.rows]

    def write(self):
        result = persist_property_match(property_id=self.prop.pk, notice_id=self.notice.pk,
                                        verified_associations=self.links)
        self.assertFalse(result["automatic_alert_allowed"])
        return result

    def assert_empty(self, status):
        self.assertEqual(self.write()["status"], status)
        self.assertFalse(PropertyMatch.objects.exists())
        self.assertFalse(PropertyMatchEvidence.objects.exists())

    def test_pending_and_linked_evidence(self):
        result = self.write()
        self.assertEqual(result["status"], "CREATED")
        m = PropertyMatch.objects.get(pk=result["match_id"])
        self.assertEqual((m.review_status, m.match_level, m.match_score),
                         ("PENDING_REVIEW", "STRONG", 70))
        self.assertIn("STANDARD_REVIEW", m.match_summary)
        e = m.evidence.get(field_name="SURVEY")
        self.assertEqual(e.property_identifier_id, self.identifier.pk)
        self.assertEqual(e.notice_entity_id, self.rows[0].pk)
        self.assertEqual(e.normalized_extracted_value, "24/2")
        self.assertEqual(e.source_text, "೨೪/೨")
        village = m.evidence.get(field_name="village")
        self.assertEqual(village.comparison_status, "ALIAS")
        self.assertEqual(village.notice_entity_id, self.rows[1].pk)

    def test_preserve_previous_review(self):
        self.write()
        m = PropertyMatch.objects.get()
        original = list(m.evidence.values())
        for status in ("CONFIRMED", "REJECTED", "NEEDS_INFORMATION"):
            PropertyMatch.objects.filter(pk=m.pk).update(review_status=status)
            self.assertEqual(self.write()["status"], "EXISTS")
            m.refresh_from_db()
            self.assertEqual(m.review_status, status)
            self.assertEqual(list(m.evidence.values()), original)
        self.assertEqual(PropertyMatch.objects.count(), 1)

    def test_rollback(self):
        with patch.object(PropertyMatchEvidence.objects, "bulk_create",
                          side_effect=RuntimeError("simulated evidence failure")):
            with self.assertRaisesRegex(RuntimeError, "simulated evidence failure"):
                self.write()
        self.assertFalse(PropertyMatch.objects.exists())
        self.assertFalse(PropertyMatchEvidence.objects.exists())

    def test_inactive_company(self):
        Company.objects.filter(pk=self.company.pk).update(status="INACTIVE")
        self.assert_empty("BLOCKED")

    def test_paused_property(self):
        Property.objects.filter(pk=self.prop.pk).update(monitoring_status="PAUSED")
        self.assert_empty("BLOCKED")

    def test_rejected_notice(self):
        Notice.objects.filter(pk=self.notice.pk).update(status="REJECTED")
        self.assert_empty("BLOCKED")

    def test_foreign_entity(self):
        foreign = NoticeEntity.objects.create(notice=Notice.objects.create(),
                                              entity_type="SURVEY_NUMBER", value="24/2")
        self.links[0] = (foreign.pk, "A")
        self.assert_empty("MANUAL_REVIEW")

    def test_different_subdivision(self):
        NoticeEntity.objects.filter(pk=self.rows[0].pk).update(value="24/3")
        self.assert_empty("SKIPPED")

    def test_conflict_evidence(self):
        NoticeEntity.objects.filter(pk=self.rows[1].pk).update(value="Village: Yelahanka")
        self.assertEqual(self.write()["status"], "CREATED")
        m = PropertyMatch.objects.get()
        self.assertEqual(m.match_level, "CONFLICT")
        self.assertEqual(m.evidence.get(field_name="village").comparison_status, "CONFLICT")
