from datetime import timedelta
from secrets import token_hex

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from companies.models import InternalAccountInvitation


class InternalInvitationModelTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.issuer = User.objects.create_user(
            username="invitation_issuer",
            is_staff=True,
            is_superuser=True,
        )

        cls.operator = User.objects.create_user(
            username="invited_employee",
            is_staff=True,
        )

        cls.group = Group.objects.create(
            name="EstateGuard Employees"
        )

    def create_invitation(self, **overrides):
        values = {
            "email": "employee@example.com",
            "token_hash": token_hex(32),
            "group": self.group,
            "issued_by": self.issuer,
            "expires_at": timezone.now() + timedelta(hours=24),
        }

        values.update(overrides)

        return InternalAccountInvitation.objects.create(
            **values
        )

    def assert_invalid(self, **overrides):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_invitation(**overrides)

    def test_create_valid_invitation(self):
        invitation = self.create_invitation()

        self.assertIsNotNone(invitation.pk)
        self.assertIsNone(invitation.used_at)
        self.assertIsNone(invitation.revoked_at)

    def test_duplicate_token_hash_rejected(self):
        invitation = self.create_invitation()

        self.assert_invalid(
            email="another@example.com",
            token_hash=invitation.token_hash,
        )

    def test_duplicate_open_email_rejected(self):
        self.create_invitation()
        self.assert_invalid()

    def test_case_insensitive_email_uniqueness(self):
        self.create_invitation()

        self.assert_invalid(
            email="EMPLOYEE@EXAMPLE.COM"
        )

    def test_different_emails_allowed(self):
        self.create_invitation()
        self.create_invitation(email="another@example.com")

        self.assertEqual(
            InternalAccountInvitation.objects.count(), 2
        )

    def test_reissue_after_revocation(self):
        invitation = self.create_invitation()

        invitation.revoked_at = timezone.now()
        invitation.revoked_by = self.issuer
        invitation.save()

        self.create_invitation()

        self.assertEqual(
            InternalAccountInvitation.objects.count(), 2
        )

    def test_used_timestamp_requires_user(self):
        self.assert_invalid(used_at=timezone.now())

    def test_used_user_requires_timestamp(self):
        self.assert_invalid(used_by=self.operator)

    def test_revocation_timestamp_requires_actor(self):
        self.assert_invalid(revoked_at=timezone.now())

    def test_revocation_actor_requires_timestamp(self):
        self.assert_invalid(revoked_by=self.issuer)

    def test_used_and_revoked_state_rejected(self):
        self.assert_invalid(
            used_at=timezone.now(),
            used_by=self.operator,
            revoked_at=timezone.now(),
            revoked_by=self.issuer,
        )

    def test_invalid_expiry_rejected(self):
        self.assert_invalid(
            expires_at=timezone.now() - timedelta(hours=1)
        )

    def test_valid_used_state(self):
        invitation = self.create_invitation()

        invitation.used_at = timezone.now()
        invitation.used_by = self.operator
        invitation.save()
        invitation.refresh_from_db()

        self.assertEqual(
            invitation.used_by_id,
            self.operator.pk,
        )

    def test_same_account_cannot_accept_two_invitations(self):
        invitation = self.create_invitation()

        invitation.used_at = timezone.now()
        invitation.used_by = self.operator
        invitation.save()

        self.assert_invalid(
            email="another@example.com",
            used_at=timezone.now(),
            used_by=self.operator,
        )
