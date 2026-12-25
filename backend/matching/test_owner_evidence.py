from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from matching import test_verified_associations as fixtures
from matching.models import PropertyMatch

from matching.services.verified_associations import (
    record_review,
    review_snapshot,
    persist_verified_match,
)

from matching.services.match_persistence import (
    persist_property_match,
)

from notices.models import NoticeEntity


class OwnerEvidenceTests(TestCase):

    def setUp(self):

        fixtures.VerifiedAssociationTests.setUp(self)

        self.owner = NoticeEntity.objects.create(
            notice=self.notice,
            entity_type="OWNER",
            value="ಅರ್. ಶೋಭಾರಾಣಿ ಆರ್.",
            confidence="LOW",
            source_text="Original owner reference",
        )

        self.links.append((self.owner.pk, "A"))

    def verify(self, ids):

        snap = review_snapshot(
            notice_id=self.notice.pk,
            reviewer=self.user,
        )

        return record_review(
            notice_id=self.notice.pk,
            reviewer=self.user,
            expected_digest=snap["digest"],
            expected_revision=snap["revision"],
            decision="VERIFIED",
            assignments=self.links,
            reason="Checked source",
            reviewed_owner_ids=ids,
        )

    def write(self):

        return persist_verified_match(
            property_id=self.prop.pk,
            notice_id=self.notice.pk,
        )

    def test_missing_check(self):

        with self.assertRaises(ValidationError):
            self.verify([])

    def test_unanchored(self):

        self.links[-1] = (self.owner.pk, "B")

        with self.assertRaises(ValidationError):
            self.verify([self.owner.pk])

    def test_direct_call_blocked(self):

        result = persist_property_match(
            property_id=self.prop.pk,
            notice_id=self.notice.pk,
            verified_associations=self.links,
        )

        self.assertEqual(result["status"], "MANUAL_REVIEW")
        self.assertFalse(PropertyMatch.objects.exists())

    def test_preserve_evidence(self):

        self.verify([self.owner.pk])

        result = self.write()

        self.assertEqual(result["status"], "CREATED")
        self.assertFalse(result["automatic_alert_allowed"])

        match = PropertyMatch.objects.get()

        self.assertEqual(match.review_status, "PENDING_REVIEW")
        self.assertEqual(match.match_score, 70)
        self.assertIn("OWNER", match.conflicting_fields)

        row = match.evidence.get(field_name="OWNER")

        self.assertEqual(row.notice_entity_id, self.owner.pk)
        self.assertEqual(row.source_text, self.owner.source_text)
        self.assertIn("NAME_NOT_MATCHED", row.explanation)

    def test_unrelated_unmapped_still_blocks(self):

        other = NoticeEntity.objects.create(
            notice=self.notice,
            entity_type="OTHER",
            value="Unknown",
        )

        self.links.append((other.pk, "A"))

        self.verify([self.owner.pk])

        self.assertEqual(
            self.write()["status"],
            "MANUAL_REVIEW",
        )

    def test_edit_requires_new_review(self):

        self.verify([self.owner.pk])

        self.owner.value = "Changed"
        self.owner.save()

        self.assertEqual(
            self.write()["status"],
            "MANUAL_REVIEW",
        )

    def test_admin_check(self):

        admin_owner = get_user_model().objects.create_user(
            username="owner_evidence_admin",
            is_staff=True,
            is_superuser=True,
        )

        self.client.force_login(admin_owner)

        url = reverse(
            "admin:matching_schedule_review",
            args=[self.notice.pk],
        )

        response = self.client.get(url)

        self.assertContains(response, "Owner references")

        form = response.context["form"]

        data = {
            "decision": "VERIFIED",
            "reason": "Checked source",
            "confirm": "on",
            "digest": form["digest"].value(),
            "revision": form["revision"].value(),
            **{
                f"entity_{pk}": key
                for pk, key in self.links
            },
        }

        self.assertContains(
            self.client.post(url, data),
            "Check each owner reference",
        )

        data[f"owner_check_{self.owner.pk}"] = "on"

        self.assertRedirects(
            self.client.post(url, data),
            url,
        )
