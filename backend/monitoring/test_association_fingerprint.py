from django.test import TestCase

from notices.models import Notice, NoticeEntity

from monitoring.services.association_fingerprint import (
    build_notice_evidence_snapshot,
    calculate_evidence_fingerprint,
    get_notice_evidence_fingerprint,
    is_evidence_fingerprint_current,
)


class AssociationFingerprintTests(TestCase):

    def setUp(self):
        self.notice = Notice.objects.create(
            title="Property Public Notice",
            notice_text="Survey number 24/2.",
            status=Notice.Status.APPROVED,
        )

        self.entity = NoticeEntity.objects.create(
            notice=self.notice,
            entity_type="SURVEY_NUMBER",
            value="24/2",
            confidence="HIGH",
            source_text="Survey number 24/2",
        )

    def fingerprint(self):
        return get_notice_evidence_fingerprint(
            self.notice.pk
        )

    def test_sha256_length(self):
        self.assertEqual(
            len(self.fingerprint()),
            64,
        )

    def test_deterministic_fingerprint(self):
        self.assertEqual(
            self.fingerprint(),
            self.fingerprint(),
        )

    def test_dictionary_order_independent(self):
        first = {"a": 1, "b": 2}
        second = {"b": 2, "a": 1}

        self.assertEqual(
            calculate_evidence_fingerprint(first),
            calculate_evidence_fingerprint(second),
        )

    def test_entity_value_change(self):
        before = self.fingerprint()

        NoticeEntity.objects.filter(
            pk=self.entity.pk
        ).update(value="24/3")

        self.assertNotEqual(
            before,
            self.fingerprint(),
        )

    def test_entity_type_change(self):
        before = self.fingerprint()

        NoticeEntity.objects.filter(
            pk=self.entity.pk
        ).update(entity_type="PLOT_NUMBER")

        self.assertNotEqual(
            before,
            self.fingerprint(),
        )

    def test_confidence_change(self):
        before = self.fingerprint()

        NoticeEntity.objects.filter(
            pk=self.entity.pk
        ).update(confidence="LOW")

        self.assertNotEqual(
            before,
            self.fingerprint(),
        )

    def test_source_text_change(self):
        before = self.fingerprint()

        NoticeEntity.objects.filter(
            pk=self.entity.pk
        ).update(source_text="Corrected evidence")

        self.assertNotEqual(
            before,
            self.fingerprint(),
        )

    def test_entity_addition(self):
        before = self.fingerprint()

        NoticeEntity.objects.create(
            notice=self.notice,
            entity_type="LOCATION",
            value="Village: Test Village",
        )

        self.assertNotEqual(
            before,
            self.fingerprint(),
        )

    def test_entity_deletion(self):
        before = self.fingerprint()

        self.entity.delete()

        self.assertNotEqual(
            before,
            self.fingerprint(),
        )

    def test_notice_text_change(self):
        before = self.fingerprint()

        Notice.objects.filter(
            pk=self.notice.pk
        ).update(notice_text="Corrected public notice")

        self.assertNotEqual(
            before,
            self.fingerprint(),
        )

    def test_notice_title_change(self):
        before = self.fingerprint()

        Notice.objects.filter(
            pk=self.notice.pk
        ).update(title="Corrected title")

        self.assertNotEqual(
            before,
            self.fingerprint(),
        )

    def test_notice_status_change(self):
        before = self.fingerprint()

        Notice.objects.filter(
            pk=self.notice.pk
        ).update(status=Notice.Status.REJECTED)

        self.assertNotEqual(
            before,
            self.fingerprint(),
        )

    def test_kannada_evidence_preserved(self):
        NoticeEntity.objects.filter(
            pk=self.entity.pk
        ).update(value="೨೪/೨")

        snapshot = build_notice_evidence_snapshot(
            self.notice.pk
        )

        self.assertEqual(
            snapshot["entities"][0]["value"],
            "೨೪/೨",
        )

        self.assertEqual(
            len(self.fingerprint()),
            64,
        )

    def test_other_notice_does_not_affect_fingerprint(self):
        before = self.fingerprint()

        other = Notice.objects.create(
            title="Other notice",
            notice_text="Another property",
        )

        NoticeEntity.objects.create(
            notice=other,
            entity_type="SURVEY_NUMBER",
            value="99",
        )

        self.assertEqual(
            before,
            self.fingerprint(),
        )

    def test_current_fingerprint_accepted(self):
        self.assertTrue(
            is_evidence_fingerprint_current(
                self.notice.pk,
                self.fingerprint(),
            )
        )

    def test_stale_fingerprint_rejected(self):
        before = self.fingerprint()

        NoticeEntity.objects.filter(
            pk=self.entity.pk
        ).update(value="100")

        self.assertFalse(
            is_evidence_fingerprint_current(
                self.notice.pk,
                before,
            )
        )

    def test_empty_fingerprint_rejected(self):
        self.assertFalse(
            is_evidence_fingerprint_current(
                self.notice.pk,
                "",
            )
        )

    def test_missing_notice_rejected(self):
        notice_id = self.notice.pk
        before = self.fingerprint()

        self.notice.delete()

        self.assertFalse(
            is_evidence_fingerprint_current(
                notice_id,
                before,
            )
        )

    def test_empty_entity_snapshot(self):
        self.entity.delete()

        snapshot = build_notice_evidence_snapshot(
            self.notice.pk
        )

        self.assertEqual(
            snapshot["entities"],
            [],
        )
