from io import StringIO
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from companies.models import InternalAccountInvitation

from companies.services.internal_roles import (
    MANAGER_GROUP,
    EMPLOYEE_GROUP,
)

from companies.services.internal_invitations import (
    InvitationConflict,
    hash_invitation_code,
    issue_invitation,
    revoke_invitation,
)


class InternalInvitationServiceTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.owner = User.objects.create_user(
            username="invite_owner",
            is_staff=True,
            is_superuser=True,
        )

        cls.manager = User.objects.create_user(
            username="invite_manager",
            is_staff=True,
        )

        cls.employee = User.objects.create_user(
            username="invite_employee",
            is_staff=True,
        )

        cls.manager.groups.add(
            Group.objects.get(name=MANAGER_GROUP)
        )

        cls.employee.groups.add(
            Group.objects.get(name=EMPLOYEE_GROUP)
        )

    def issue(self, **overrides):
        values = {
            "actor": self.owner,
            "email": "new@example.com",
            "role": "EMPLOYEE",
        }

        values.update(overrides)
        return issue_invitation(**values)

    def test_owner_invites_manager(self):
        invite, code = self.issue(role="MANAGER")

        self.assertEqual(invite.group.name, MANAGER_GROUP)
        self.assertEqual(
            invite.token_hash,
            hash_invitation_code(code),
        )
        self.assertNotEqual(invite.token_hash, code)

    def test_manager_invites_employee(self):
        invite, _ = self.issue(actor=self.manager)

        self.assertEqual(invite.group.name, EMPLOYEE_GROUP)
        self.assertEqual(invite.issued_by, self.manager)

    def test_manager_cannot_invite_manager(self):
        with self.assertRaises(PermissionDenied):
            self.issue(
                actor=self.manager,
                role="MANAGER",
            )

    def test_employee_cannot_issue_invitation(self):
        with self.assertRaises(PermissionDenied):
            self.issue(actor=self.employee)

    def test_owner_role_cannot_be_invited(self):
        with self.assertRaises(ValidationError):
            self.issue(role="OWNER")

    def test_email_normalized(self):
        invite, _ = self.issue(
            email=" NEW@EXAMPLE.COM "
        )

        self.assertEqual(
            invite.email,
            "new@example.com",
        )

    def test_duplicate_invitation_denied(self):
        self.issue()

        with self.assertRaises(InvitationConflict):
            self.issue(email="NEW@EXAMPLE.COM")

    def test_invalid_expiry_denied(self):
        with self.assertRaises(ValidationError):
            self.issue(ttl_hours=100)

    def test_existing_account_denied(self):

        get_user_model().objects.create_user(
            username="existing",
            email="new@example.com",
        )

        with self.assertRaises(InvitationConflict):
            self.issue()

    def test_manager_revokes_employee_invitation(self):
        invite, _ = self.issue()

        revoke_invitation(
            actor=self.manager,
            invitation_id=invite.pk,
        )

        invite.refresh_from_db()

        self.assertIsNotNone(invite.revoked_at)
        self.assertEqual(
            invite.revoked_by, self.manager
        )

    def test_manager_cannot_revoke_manager_invitation(self):
        invite, _ = self.issue(role="MANAGER")

        with self.assertRaises(PermissionDenied):
            revoke_invitation(
                actor=self.manager,
                invitation_id=invite.pk,
            )

    def test_expired_invitation_can_be_reissued(self):
        invite, old_code = self.issue()

        now = timezone.now()

        InternalAccountInvitation.objects.filter(
            pk=invite.pk
        ).update(
            issued_at=now - timedelta(days=2),
            expires_at=now - timedelta(days=1),
        )

        new_invite, new_code = self.issue()

        invite.refresh_from_db()

        self.assertIsNotNone(invite.revoked_at)
        self.assertNotEqual(invite.pk, new_invite.pk)
        self.assertNotEqual(old_code, new_code)

    def test_revoked_invitation_can_be_reissued(self):
        invite, _ = self.issue()

        revoke_invitation(
            actor=self.owner,
            invitation_id=invite.pk,
        )

        new_invite, _ = self.issue()

        self.assertNotEqual(invite.pk, new_invite.pk)
