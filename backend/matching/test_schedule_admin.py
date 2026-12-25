from django.test import Client, TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from matching import test_verified_associations as fixtures
from matching.models import ScheduleAssociationReview as Review


class ScheduleAdminTests(TestCase):
    def setUp(self):
        fixtures.VerifiedAssociationTests.setUp(self)

        self.admin_owner = get_user_model().objects.create_user(
            username="schedule_admin_owner",
            is_staff=True,
            is_superuser=True,
        )

        self.client.force_login(self.admin_owner)
        self.url = reverse("admin:matching_schedule_review", args=[self.notice.pk])
        self.queue = reverse("admin:matching_scheduleassociationreview_changelist")

    def payload(self):
        form = self.client.get(self.url).context["form"]
        return {"decision": "VERIFIED", "reason": "Manual comparison", "confirm": "on",
                "digest": form["digest"].value(), "revision": form["revision"].value(),
                **{f"entity_{row.pk}": "A" for row in self.rows}}

    def test_queue(self):
        self.assertContains(self.client.get(self.queue), self.url)

    def test_blank_assignments(self):
        form = self.client.get(self.url).context["form"]
        self.assertFalse(form[f"entity_{self.rows[0].pk}"].value())
        self.assertFalse(Review.objects.exists())

    def test_verify_revoke(self):
        self.assertRedirects(self.client.post(self.url, self.payload()), self.url)
        data = self.payload()
        data["decision"] = "REVOKED"
        self.assertRedirects(self.client.post(self.url, data), self.url)
        self.assertEqual(Review.objects.count(), 2)
        self.assertEqual(Review.objects.latest("pk").decision, "REVOKED")

    def test_permission(self):
        other = get_user_model().objects.create_user(username="unauthorized", is_staff=True)
        data = self.payload()
        for account in (other, self.user):
            self.client.force_login(account)
            self.assertEqual(
                self.client.get(self.queue).status_code, 403
            )
            self.assertEqual(
                self.client.post(self.url, data).status_code, 403
            )

        self.assertFalse(Review.objects.exists())

    def test_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin_owner)
        self.assertEqual(client.post(self.url, self.payload()).status_code, 403)

    def test_missing_field(self):
        data = self.payload()
        del data[f"entity_{self.rows[0].pk}"]
        self.assertEqual(self.client.post(self.url, data).status_code, 200)
        self.assertFalse(Review.objects.exists())

    def test_confirmation(self):
        data = self.payload()
        data.pop("confirm")
        self.client.post(self.url, data)
        self.assertFalse(Review.objects.exists())

    def test_stale(self):
        data = self.payload()
        self.notice.entities.update(value="changed")
        self.assertContains(self.client.post(self.url, data), "Reload and review again")
        self.assertFalse(Review.objects.exists())

    def test_escaped_text(self):
        self.notice.notice_text = "<script>test()</script>"
        self.notice.save()
        self.assertContains(self.client.get(self.url), "&lt;script&gt;test()&lt;/script&gt;")
