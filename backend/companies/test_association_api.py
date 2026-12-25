from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import TestCase

from rest_framework.test import APIClient

from matching.models import ScheduleAssociationReview
from matching.services.verified_associations import (
    get_verified_associations,
)


class ScheduleAssociationAPITests(TestCase):

    def setUp(self):

        from matching.test_verified_associations import (
            VerifiedAssociationTests,
        )

        VerifiedAssociationTests.setUp(self)

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        self.manager = self.user

        self.manager.groups.add(
            Group.objects.get(name="EstateGuard Managers")
        )

        self.employee = get_user_model().objects.create_user(
            username="association_employee",
            is_staff=True,
        )

        self.employee.groups.add(
            Group.objects.get(name="EstateGuard Employees")
        )

        self.customer = get_user_model().objects.create_user(
            username="association_customer",
        )

        self.client = APIClient()

        self.url = (
            f"/api/v1/internal/notices/"
            f"{self.notice.pk}/schedule-associations/"
        )

        self.client.force_login(self.manager)

    def payload(self, **changes):

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code, 200, response.data
        )

        snapshot = response.data

        data = {
            "decision": "VERIFIED",
            "expected_digest": snapshot["digest"],
            "expected_revision": snapshot["revision"],
            "assignments": [
                {
                    "entity_id": entity_id,
                    "schedule_key": schedule_key,
                }
                for entity_id, schedule_key in self.links
            ],
            "reviewed_owner_ids": list(
                self.notice.entities.filter(
                    entity_type="OWNER"
                ).values_list("pk", flat=True)
            ),
            "reason": "Verified synthetic property schedule.",
            "confirm": True,
        }

        data.update(changes)

        return data

    def submit(self, **changes):

        return self.client.post(
            self.url,
            self.payload(**changes),
            format="json",
        )

    def test_manager_snapshot(self):

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["can_review"])
        self.assertEqual(len(response.data["digest"]), 64)

        self.assertIn(
            "no-store",
            response["Cache-Control"],
        )

    def test_manager_verifies_association(self):

        response = self.submit()

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.assertEqual(
            response.data["review"]["decision"],
            "VERIFIED",
        )

        self.assertEqual(
            get_verified_associations(
                notice_id=self.notice.pk
            ),
            sorted(self.links),
        )

        self.assertFalse(
            response.data["automatic_alert_allowed"]
        )

    def test_employee_read_only(self):

        self.client.force_login(self.employee)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["can_review"])
        self.assertIsNone(response.data["digest"])

    def test_employee_verification_denied(self):

        payload = self.payload()

        self.client.force_login(self.employee)

        response = self.client.post(
            self.url, payload, format="json"
        )

        self.assertEqual(response.status_code, 403)

    def test_direct_permission_escalation_denied(self):

        payload = self.payload()

        self.employee.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="matching",
                codename="verify_schedule_associations",
            )
        )

        self.client.force_login(self.employee)

        response = self.client.post(
            self.url, payload, format="json"
        )

        self.assertEqual(response.status_code, 403)

    def test_customer_denied(self):

        self.client.force_login(self.customer)

        self.assertEqual(
            self.client.get(self.url).status_code,
            403,
        )

    def test_anonymous_denied(self):

        self.client.logout()

        self.assertIn(
            self.client.get(self.url).status_code,
            [401, 403],
        )

    def test_missing_confirmation(self):

        response = self.submit(confirm=False)

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            ScheduleAssociationReview.objects.filter(
                notice=self.notice
            ).exists()
        )

    def test_missing_reason(self):

        self.assertEqual(
            self.submit(reason=" ").status_code,
            400,
        )

    def test_unknown_entity_rejected(self):

        response = self.submit(assignments=[
            {
                "entity_id": 999999999,
                "schedule_key": "SCHEDULE-A",
            },
        ])

        self.assertEqual(response.status_code, 400)

    def test_stale_revision_rejected(self):

        old_payload = self.payload()

        self.assertEqual(
            self.submit().status_code,
            200,
        )

        response = self.client.post(
            self.url,
            old_payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_changed_evidence_rejected(self):

        old_payload = self.payload()

        self.notice.entities.update(
            source_text="Modified synthetic evidence"
        )

        response = self.client.post(
            self.url,
            old_payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_manager_revocation(self):

        self.assertEqual(
            self.submit().status_code,
            200,
        )

        response = self.submit(
            decision="REVOKED",
            assignments=[],
            reviewed_owner_ids=[],
            reason="Synthetic association revocation.",
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.assertEqual(
            get_verified_associations(
                notice_id=self.notice.pk
            ),
            [],
        )

    def test_csrf_required(self):

        payload = self.payload()

        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.manager)

        response = client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 403)
