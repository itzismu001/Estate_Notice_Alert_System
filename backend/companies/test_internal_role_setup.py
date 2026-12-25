from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from companies.services.internal_roles import (
    MANAGER_GROUP,
    EMPLOYEE_GROUP,
    MANAGER_PERMISSIONS,
    EMPLOYEE_PERMISSIONS,
)


class InternalRoleSetupTests(TestCase):

    def run_setup(self, apply=False):
        call_command(
            "setup_internal_roles",
            apply=apply,
            stdout=StringIO(),
        )

    def group_permissions(self, name):
        group = Group.objects.get(name=name)

        return {
            f"{app}.{codename}"
            for app, codename in group.permissions.values_list(
                "content_type__app_label",
                "codename",
            )
        }

    def test_dry_run_creates_no_groups(self):
        self.run_setup()

        self.assertFalse(
            Group.objects.filter(
                name__in=[MANAGER_GROUP, EMPLOYEE_GROUP]
            ).exists()
        )

    def test_manager_permissions_exact(self):
        self.run_setup(apply=True)

        self.assertEqual(
            self.group_permissions(MANAGER_GROUP),
            MANAGER_PERMISSIONS,
        )

    def test_employee_permissions_exact(self):
        self.run_setup(apply=True)

        self.assertEqual(
            self.group_permissions(EMPLOYEE_GROUP),
            EMPLOYEE_PERMISSIONS,
        )

    def test_repeat_execution_idempotent(self):
        self.run_setup(apply=True)
        self.run_setup(apply=True)

        self.assertEqual(
            Group.objects.filter(
                name__in=[MANAGER_GROUP, EMPLOYEE_GROUP]
            ).count(),
            2,
        )

    def test_unauthorized_permission_removed(self):
        self.run_setup(apply=True)

        group = Group.objects.get(name=EMPLOYEE_GROUP)

        permission = Permission.objects.get(
            content_type__app_label="companies",
            codename="delete_company",
        )

        group.permissions.add(permission)

        self.run_setup(apply=True)

        self.assertEqual(
            self.group_permissions(EMPLOYEE_GROUP),
            EMPLOYEE_PERMISSIONS,
        )

    def test_missing_permission_blocks_setup(self):
        Permission.objects.filter(
            content_type__app_label="matching",
            codename="verify_schedule_associations",
        ).delete()

        with self.assertRaises(CommandError):
            self.run_setup(apply=True)

        self.assertFalse(
            Group.objects.filter(
                name__in=[MANAGER_GROUP, EMPLOYEE_GROUP]
            ).exists()
        )

    def test_populated_group_changes_blocked(self):
        group = Group.objects.create(
            name=EMPLOYEE_GROUP
        )

        user = get_user_model().objects.create_user(
            username="assigned_employee",
            is_staff=True,
        )

        user.groups.add(group)

        with self.assertRaises(CommandError):
            self.run_setup(apply=True)

        self.assertFalse(
            Group.objects.filter(name=MANAGER_GROUP).exists()
        )

        self.assertEqual(group.permissions.count(), 0)
