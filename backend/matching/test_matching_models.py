from django.test import TestCase
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError

from companies.models import Company
from properties.models import Property, PropertyIdentifier
from notices.models import Notice, NoticeEntity
from matching.models import PropertyMatch, PropertyMatchEvidence


class MatchingModelTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.company = Company.objects.create(
            company_code="TEST001",
            name="Skyline Developers",
            contact_person="Test User",
            email="test@example.com",
            phone="0000000000",
            address="Whitefield",
            city="Bengaluru",
            postal_code="560066",
        )

        cls.record = Property.objects.create(
            company=cls.company,
            property_code="PROP001",
            project_name="Skyline Green Meadows",
            property_type="RESIDENTIAL",
            current_owner="Skyline Developers",
            district="Bengaluru Urban",
            taluk="Bengaluru North",
            village="Mallathahalli",
        )

        cls.identifier = PropertyIdentifier.objects.create(
            property=cls.record,
            identifier_type="SURVEY",
            value="24",
            hissa_number="2",
        )

        cls.notice = Notice.objects.create(
            title="Test Public Notice",
            notice_text="Survey No. 24/2, Mallathahalli",
            status="APPROVED",
        )

        cls.entity = NoticeEntity.objects.create(
            notice=cls.notice,
            entity_type="SURVEY_NUMBER",
            value="24/2",
            source_text="Survey No. 24/2",
        )

    def create_match(self, score=85):

        return PropertyMatch.objects.create(
            property=self.record,
            notice=self.notice,
            match_level="STRONG",
            match_score=score,
            matched_fields=["SURVEY", "VILLAGE"],
        )

    def create_evidence(self, match):

        return PropertyMatchEvidence.objects.create(
            match=match,
            notice_entity=self.entity,
            property_identifier=self.identifier,
            field_name="SURVEY",
            registered_value="24/2",
            extracted_value="೨೪/೨",
            normalized_registered_value="24/2",
            normalized_extracted_value="24/2",
            comparison_status="NORMALIZED",
            source_text="Survey No. 24/2",
        )

    def test_match_creation(self):
        self.create_match()
        self.assertEqual(PropertyMatch.objects.count(), 1)

    def test_default_review_status(self):
        match = self.create_match()
        self.assertEqual(match.review_status, "PENDING_REVIEW")

    def test_property_relationship(self):
        match = self.create_match()
        self.assertEqual(match.property, self.record)

    def test_notice_relationship(self):
        match = self.create_match()
        self.assertEqual(match.notice, self.notice)

    def test_company_relationship(self):
        match = self.create_match()
        self.assertEqual(match.property.company, self.company)

    def test_duplicate_match_blocked(self):
        self.create_match()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_match()

    def test_score_above_limit(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_match(101)

    def test_negative_score(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_match(-1)

    def test_zero_score(self):
        match = self.create_match(0)
        self.assertEqual(match.match_score, 0)

    def test_maximum_score(self):
        match = self.create_match(100)
        self.assertEqual(match.match_score, 100)

    def test_property_deletion_protected(self):
        self.create_match()

        with self.assertRaises(ProtectedError):
            self.record.delete()

    def test_notice_deletion_protected(self):
        self.create_match()

        with self.assertRaises(ProtectedError):
            self.notice.delete()

    def test_evidence_creation(self):
        match = self.create_match()
        self.create_evidence(match)
        self.assertEqual(match.evidence.count(), 1)

    def test_original_kannada_preserved(self):
        match = self.create_match()
        evidence = self.create_evidence(match)
        evidence.refresh_from_db()
        self.assertEqual(evidence.extracted_value, "೨೪/೨")

    def test_normalized_value_preserved(self):
        match = self.create_match()
        evidence = self.create_evidence(match)

        self.assertEqual(
            evidence.normalized_extracted_value,
            "24/2",
        )

    def test_entity_deletion_preserves_evidence(self):
        match = self.create_match()
        evidence = self.create_evidence(match)

        self.entity.delete()
        evidence.refresh_from_db()

        self.assertIsNone(evidence.notice_entity)
        self.assertEqual(evidence.extracted_value, "೨೪/೨")

    def test_identifier_deletion_preserves_evidence(self):
        match = self.create_match()
        evidence = self.create_evidence(match)

        self.identifier.delete()
        evidence.refresh_from_db()

        self.assertIsNone(evidence.property_identifier)
        self.assertEqual(evidence.registered_value, "24/2")

    def test_multiple_evidence_records(self):
        match = self.create_match()
        self.create_evidence(match)

        PropertyMatchEvidence.objects.create(
            match=match,
            field_name="VILLAGE",
            registered_value="Mallathahalli",
            extracted_value="Mallathahalli",
            comparison_status="EXACT",
        )

        self.assertEqual(match.evidence.count(), 2)

    def test_matched_fields_storage(self):
        match = self.create_match()
        match.refresh_from_db()

        self.assertEqual(
            match.matched_fields,
            ["SURVEY", "VILLAGE"],
        )

    def test_algorithm_version(self):
        match = self.create_match()
        self.assertEqual(match.algorithm_version, "1.0")

    def test_multiple_notices_same_property(self):
        self.create_match()

        second_notice = Notice.objects.create(
            title="Second Test Notice"
        )

        PropertyMatch.objects.create(
            property=self.record,
            notice=second_notice,
            match_level="POTENTIAL",
            match_score=65,
        )

        self.assertEqual(
            self.record.notice_matches.count(),
            2,
        )

    def test_review_status_update(self):
        match = self.create_match()
        match.review_status = "CONFIRMED"
        match.save()
        match.refresh_from_db()

        self.assertEqual(
            match.review_status,
            "CONFIRMED",
        )
