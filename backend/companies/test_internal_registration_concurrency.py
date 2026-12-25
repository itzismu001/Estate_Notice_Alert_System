from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command

from django.db import (
    connection,
    connections,
    close_old_connections,
)

from django.test import TransactionTestCase

from companies.models import InternalAccountInvitation

from companies.services.internal_invitations import (
    InvitationConflict,
    RegistrationRejected,
    issue_invitation,
    redeem_invitation,
    revoke_invitation,
)


class RegistrationConcurrencyTests(TransactionTestCase):

    def setUp(self):

        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL concurrency test.")

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        self.owner = User.objects.create_user(
            username="concurrent_owner",
            is_staff=True,
            is_superuser=True,
        )

        self.manager = User.objects.create_user(
            username="concurrent_manager",
            is_staff=True,
        )

        self.manager.groups.add(
            Group.objects.get(name="EstateGuard Managers")
        )

        self.invite, self.code = issue_invitation(
            actor=self.owner,
            email="concurrent@example.com",
            role="EMPLOYEE",
        )

    def redeem(self, username, **overrides):
        values = {
            "email": "concurrent@example.com",
            "username": username,
            "first_name": "Test",
            "last_name": "Employee",
            "password": "Frosty-Orange!7829",
            "password_confirm": "Frosty-Orange!7829",
            "invitation_code": self.code,
        }

        values.update(overrides)

        return redeem_invitation(**values)

    def race(self, first, second):

        barrier = Barrier(2)

        def worker(operation):
            close_old_connections()

            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SET lock_timeout = '10s'"
                    )
                    cursor.execute(
                        "SET statement_timeout = '20s'"
                    )

                barrier.wait(timeout=10)

                try:
                    operation()
                    return "success"

                except (
                    RegistrationRejected,
                    InvitationConflict,
                ):
                    return "rejected"

            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(worker, first)
            b = pool.submit(worker, second)

            return [
                a.result(timeout=30),
                b.result(timeout=30),
            ]

    def test_same_invitation_cannot_create_two_accounts(self):

        results = self.race(
            lambda: self.redeem("concurrent_a"),
            lambda: self.redeem("concurrent_b"),
        )

        self.assertCountEqual(
            results, ["success", "rejected"]
        )

        self.assertEqual(
            get_user_model().objects.filter(
                email="concurrent@example.com"
            ).count(),
            1,
        )

        self.invite.refresh_from_db()

        self.assertIsNotNone(self.invite.used_at)
        self.assertIsNotNone(self.invite.used_by)

    def test_duplicate_username_concurrent_registration(self):

        other_invite, other_code = issue_invitation(
            actor=self.owner,
            email="another@example.com",
            role="EMPLOYEE",
        )

        results = self.race(
            lambda: self.redeem("same_username"),
            lambda: self.redeem(
                "same_username",
                email="another@example.com",
                invitation_code=other_code,
            ),
        )

        self.assertCountEqual(
            results, ["success", "rejected"]
        )

        self.assertEqual(
            get_user_model().objects.filter(
                username="same_username"
            ).count(),
            1,
        )

        self.assertEqual(
            InternalAccountInvitation.objects.filter(
                pk__in=[self.invite.pk, other_invite.pk],
                used_at__isnull=False,
            ).count(),
            1,
        )

    def test_revocation_and_redemption_race(self):

        results = self.race(
            lambda: self.redeem("revocation_test"),
            lambda: revoke_invitation(
                actor=self.owner,
                invitation_id=self.invite.pk,
            ),
        )

        self.assertCountEqual(
            results, ["success", "rejected"]
        )

        self.invite.refresh_from_db()

        self.assertNotEqual(
            self.invite.used_at is None,
            self.invite.revoked_at is None,
        )

    def test_duplicate_invitation_issuance_race(self):

        results = self.race(
            lambda: issue_invitation(
                actor=self.owner,
                email="race@example.com",
                role="EMPLOYEE",
            ),
            lambda: issue_invitation(
                actor=self.manager,
                email="race@example.com",
                role="EMPLOYEE",
            ),
        )

        self.assertCountEqual(
            results, ["success", "rejected"]
        )

        self.assertEqual(
            InternalAccountInvitation.objects.filter(
                email="race@example.com"
            ).count(),
            1,
        )

    def test_issuance_and_redemption_race(self):

        results = self.race(
            lambda: self.redeem("registration_race"),
            lambda: issue_invitation(
                actor=self.owner,
                email="concurrent@example.com",
                role="EMPLOYEE",
            ),
        )

        self.assertEqual(
            results, ["success", "rejected"]
        )

        self.assertFalse(
            InternalAccountInvitation.objects.filter(
                email="concurrent@example.com",
                used_at__isnull=True,
                revoked_at__isnull=True,
            ).exists()
        )
