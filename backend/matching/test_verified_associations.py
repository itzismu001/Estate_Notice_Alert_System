from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from matching import test_match_persistence as fixtures
from matching.models import PropertyMatch, ScheduleAssociationReview as Review
from matching.services.verified_associations import (
    record_review, review_snapshot, get_verified_associations, persist_verified_match,
)


class VerifiedAssociationTests(TestCase):
    def setUp(self):
        fixtures.MatchPersistenceTests.setUp(self)
        self.user = get_user_model().objects.create_user(username="staff-review", is_staff=True)
        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label="matching", codename="verify_schedule_associations"))
        self.snapshot = review_snapshot(notice_id=self.notice.pk, reviewer=self.user)

    def submit(self, **changes):
        data = dict(notice_id=self.notice.pk, reviewer=self.user,
                    expected_digest=self.snapshot["digest"], expected_revision=self.snapshot["revision"],
                    decision="VERIFIED", assignments=self.links, reason="Checked property schedule")
        return record_review(**{**data, **changes})

    def current(self):
        return get_verified_associations(notice_id=self.notice.pk)

    def write(self):
        return persist_verified_match(property_id=self.prop.pk, notice_id=self.notice.pk)

    def test_missing(self):
        self.assertEqual(self.current(), [])
        self.assertEqual(self.write()["status"], "MANUAL_REVIEW")
        self.assertFalse(PropertyMatch.objects.exists())

    def test_verified(self):
        review = self.submit()
        self.assertEqual(self.current(), sorted(self.links))
        self.assertEqual(review.reviewer_id, self.user.pk)

    def test_monitoring(self):
        review = self.submit()
        result = self.write()
        self.assertEqual(result["status"], "CREATED")
        self.assertEqual(result["association_revision"], review.pk)
        self.assertFalse(result["automatic_alert_allowed"])
        self.assertEqual(PropertyMatch.objects.get().review_status, "PENDING_REVIEW")
        self.assertEqual(self.write()["status"], "EXISTS")

    def test_permission(self):
        user = get_user_model().objects.create_user(username="other", is_staff=True)
        with self.assertRaises(PermissionDenied):
            self.submit(reviewer=user)

    def test_inactive(self):
        self.user.is_active = False
        with self.assertRaises(PermissionDenied):
            self.submit()

    def test_reason(self):
        with self.assertRaises(ValidationError):
            self.submit(reason=" ")

    def test_bad_links(self):
        for links in ([], self.links[:-1], self.links + self.links, [(99999, "A")],
                      [(True, "A")], [(1, " ")], [{"entity_id": 1}], None):
            with self.assertRaises(ValidationError):
                self.submit(assignments=links)
        self.assertFalse(Review.objects.exists())

    def test_rejected(self):
        self.notice.status = "REJECTED"
        self.notice.save()
        self.snapshot = review_snapshot(notice_id=self.notice.pk, reviewer=self.user)
        with self.assertRaises(ValidationError):
            self.submit()

    def test_stale_form(self):
        self.notice.entities.update(value="changed")
        with self.assertRaises(ValidationError):
            self.submit()

    def test_competing_review(self):
        self.submit()
        with self.assertRaises(ValidationError):
            self.submit()
        self.assertEqual(Review.objects.count(), 1)

    def test_changed_entity(self):
        self.submit()
        self.notice.entities.update(source_text="changed")
        self.assertEqual(self.current(), [])
        self.assertEqual(self.write()["status"], "MANUAL_REVIEW")

    def test_text_changed(self):
        self.submit()
        self.notice.notice_text = "replacement"
        self.notice.save()
        self.assertEqual(self.current(), [])

    def test_deleted_entity(self):
        self.submit()
        self.rows[0].delete()
        self.assertFalse(self.current())

    def test_revocation(self):
        review = self.submit()
        self.submit(decision="REVOKED", assignments=[], expected_revision=review.pk)
        self.assertEqual(Review.objects.count(), 2)
        self.assertEqual(self.current(), [])
        self.assertEqual(self.write()["status"], "MANUAL_REVIEW")
