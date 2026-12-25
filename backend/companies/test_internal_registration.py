from io import StringIO
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from rest_framework.test import APITestCase, APIClient

from companies.models import InternalAccountInvitation

from companies.services.internal_invitations import (
    issue_invitation,
    revoke_invitation,
)


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "registration-tests",
        }
    }
)
class InternalRegistrationTests(APITestCase):

    base = "/api/v1/internal/auth/"

    @classmethod
    def setUpTestData(cls):
        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        cls.owner = get_user_model().objects.create_user(
            username="register_owner",
            is_staff=True,
            is_superuser=True,
        )

        cls.invite, cls.code = issue_invitation(
            actor=cls.owner,
            email="employee@example.com",
            role="EMPLOYEE",
        )

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

        self.client = APIClient(enforce_csrf_checks=True)

        self.payload = {
            "first_name": "Test",
            "last_name": "Employee",
            "username": "new_employee",
            "email": "employee@example.com",
            "password": "Frosty-Orange!7829",
            "password_confirm": "Frosty-Orange!7829",
            "invitation_code": self.code,
        }

    def register(self, **overrides):
        data = dict(self.payload)
        data.update(overrides)

        token = self.client.get(
            self.base + "csrf/"
        ).data["csrf_token"]

        return self.client.post(
            self.base + "register/",
            data,
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

    def test_employee_registration(self):
        response = self.register()

        self.assertEqual(
            response.status_code, 201, response.data
        )

        user = get_user_model().objects.get(
            username="new_employee"
        )

        self.assertTrue(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(
            user.groups.filter(
                name="EstateGuard Employees"
            ).exists()
        )

        self.assertTrue(
            user.check_password(self.payload["password"])
        )

        self.invite.refresh_from_db()

        self.assertEqual(self.invite.used_by, user)
        self.assertIsNotNone(self.invite.used_at)

    def test_manager_registration(self):
        _, code = issue_invitation(
            actor=self.owner,
            email="manager@example.com",
            role="MANAGER",
        )

        response = self.register(
            email="manager@example.com",
            username="new_manager",
            invitation_code=code,
        )

        self.assertEqual(response.status_code, 201)

        user = get_user_model().objects.get(
            username="new_manager"
        )

        self.assertTrue(
            user.groups.filter(
                name="EstateGuard Managers"
            ).exists()
        )
        self.assertFalse(user.is_superuser)

    def test_invalid_invitation_denied(self):
        self.assertEqual(
            self.register(
                invitation_code="invalid-code"
            ).status_code,
            400,
        )

    def test_wrong_email_denied(self):
        self.assertEqual(
            self.register(
                email="other@example.com"
            ).status_code,
            400,
        )

    def test_expired_invitation_denied(self):
        now = timezone.now()

        InternalAccountInvitation.objects.filter(
            pk=self.invite.pk
        ).update(
            issued_at=now - timedelta(days=2),
            expires_at=now - timedelta(days=1),
        )

        self.assertEqual(
            self.register().status_code, 400
        )

    def test_revoked_invitation_denied(self):
        revoke_invitation(
            actor=self.owner,
            invitation_id=self.invite.pk,
        )

        self.assertEqual(
            self.register().status_code, 400
        )

    def test_invitation_cannot_be_reused(self):
        self.assertEqual(
            self.register().status_code, 201
        )

        self.assertEqual(
            self.register(
                username="another_employee"
            ).status_code,
            400,
        )

    def test_password_mismatch_denied(self):
        self.assertEqual(
            self.register(
                password_confirm="DifferentPassword123!"
            ).status_code,
            400,
        )

    def test_short_password_denied(self):
        self.assertEqual(
            self.register(
                password="short",
                password_confirm="short",
            ).status_code,
            400,
        )

    def test_role_tampering_denied(self):
        self.assertEqual(
            self.register(role="MANAGER").status_code,
            400,
        )

    def test_superuser_tampering_denied(self):
        self.assertEqual(
            self.register(is_superuser=True).status_code,
            400,
        )

    def test_duplicate_username_denied(self):

        get_user_model().objects.create_user(
            username=self.payload["username"]
        )

        self.assertEqual(
            self.register().status_code, 400
        )

    def test_duplicate_email_denied(self):

        get_user_model().objects.create_user(
            username="another",
            email=self.payload["email"],
        )

        self.assertEqual(
            self.register().status_code, 400
        )

    def test_csrf_required(self):
        response = self.client.post(
            self.base + "register/",
            self.payload,
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_registration_does_not_login(self):
        self.assertEqual(
            self.register().status_code, 201
        )

        response = self.client.get(self.base + "me/")

        self.assertIn(response.status_code, [401, 403])

    def test_inactive_issuer_blocks_registration(self):
        self.owner.is_active = False
        self.owner.save(update_fields=["is_active"])

        self.assertEqual(
            self.register().status_code, 400
        )
