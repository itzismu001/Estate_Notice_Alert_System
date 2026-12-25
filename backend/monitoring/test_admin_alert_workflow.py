from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from monitoring.test_match_review import PropertyMatchReviewTests
from monitoring.models import CompanyAlert
from matching.models import PropertyMatch


class AdminAlertWorkflowTests(TestCase):

    def setUp(self):
        PropertyMatchReviewTests.setUp(self)

        self.owner = get_user_model().objects.create_user(
            username="legacy_review_owner",
            is_staff=True,
            is_superuser=True,
        )

        for app, codename in [
            ("matching", "view_propertymatch"),
            ("notices", "view_notice"),
        ]:
            self.user.user_permissions.add(
                Permission.objects.get(
                    content_type__app_label=app,
                    codename=codename,
                )
            )

        self.url = reverse(
            "admin:monitoring_property_match_review",
            kwargs={"pk": self.match_id},
        )

    def test_admin_review_and_alert(self):
        self.client.force_login(self.owner)

        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

        self.assertEqual(CompanyAlert.objects.count(), 0)

        response = self.client.post(
            self.url,
            {
                "expected_status": "PENDING_REVIEW",
                "decision": "CONFIRMED",
                "remarks": "Verified synthetic test evidence.",
                "confirm": "on",
            },
        )

        self.assertEqual(response.status_code, 302)

        match = PropertyMatch.objects.get(pk=self.match_id)

        self.assertEqual(match.review_status, "CONFIRMED")

        alert = CompanyAlert.objects.get(match=match)

        self.assertEqual(
            alert.company_id,
            match.property.company_id,
        )

        self.assertEqual(alert.status, "ACTIVE")

        print("Administrator confirmation: PASSED")
        print("Company alert generation: PASSED")

    def test_missing_confirmation(self):
        self.client.force_login(self.owner)

        response = self.client.post(
            self.url,
            {
                "expected_status": "PENDING_REVIEW",
                "decision": "CONFIRMED",
                "remarks": "Synthetic test.",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(CompanyAlert.objects.count(), 0)

    def test_unauthorized_reviewer(self):
        self.user.user_permissions.clear()
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)


class LegacyConflictProtectionTests(TestCase):

    def setUp(self):
        AdminAlertWorkflowTests.setUp(self)

    def test_owner_cannot_confirm_conflicting_match(self):

        PropertyMatch.objects.filter(
            pk=self.match_id
        ).update(
            match_level="CONFLICT"
        )

        self.client.force_login(self.owner)

        response = self.client.post(
            self.url,
            {
                "expected_status": "PENDING_REVIEW",
                "decision": "CONFIRMED",
                "remarks": "Synthetic conflict protection test",
                "confirm": "on",
            },
        )

        self.assertContains(
            response,
            "Conflicting property matches cannot be confirmed",
        )

        match = PropertyMatch.objects.get(
            pk=self.match_id
        )

        self.assertEqual(
            match.review_status,
            "PENDING_REVIEW",
        )

        self.assertFalse(
            CompanyAlert.objects.filter(
                match_id=self.match_id
            ).exists()
        )
