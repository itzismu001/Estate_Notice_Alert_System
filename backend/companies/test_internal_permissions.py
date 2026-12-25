from io import StringIO
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.auth.models import (
    AnonymousUser,
    Group,
    Permission,
)
from django.core.management import call_command
from django.test import TestCase

from companies.internal_permissions import (
    IsInternalMember,
    IsInternalManager,
    InternalActionPermission,
    has_internal_permission,
)

from companies.services.internal_roles import (
    MANAGER_GROUP,
    EMPLOYEE_GROUP,
)


class InternalPermissionTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.owner = User.objects.create_user(
            username="owner",
            is_staff=True,
            is_superuser=True,
        )

        cls.manager = User.objects.create_user(
            username="manager",
            is_staff=True,
        )

        cls.employee = User.objects.create_user(
            username="employee",
            is_staff=True,
        )

        cls.unassigned = User.objects.create_user(
            username="unassigned",
            is_staff=True,
        )

        cls.manager.groups.add(
            Group.objects.get(name=MANAGER_GROUP)
        )

        cls.employee.groups.add(
            Group.objects.get(name=EMPLOYEE_GROUP)
        )

    def request(self, user, method="GET"):
        return SimpleNamespace(
            user=user,
            method=method,
        )

    def test_owner_has_internal_access(self):
        self.assertTrue(
            IsInternalMember().has_permission(
                self.request(self.owner), None
            )
        )

    def test_manager_has_internal_access(self):
        self.assertTrue(
            IsInternalMember().has_permission(
                self.request(self.manager), None
            )
        )

    def test_employee_has_internal_access(self):
        self.assertTrue(
            IsInternalMember().has_permission(
                self.request(self.employee), None
            )
        )

    def test_anonymous_denied(self):
        self.assertFalse(
            IsInternalMember().has_permission(
                self.request(AnonymousUser()), None
            )
        )

    def test_unassigned_staff_denied(self):
        self.assertFalse(
            IsInternalMember().has_permission(
                self.request(self.unassigned), None
            )
        )

    def test_manager_access_allowed(self):
        self.assertTrue(
            IsInternalManager().has_permission(
                self.request(self.manager), None
            )
        )

    def test_employee_manager_access_denied(self):
        self.assertFalse(
            IsInternalManager().has_permission(
                self.request(self.employee), None
            )
        )

    def test_employee_can_view_company(self):
        self.assertTrue(
            has_internal_permission(
                self.employee,
                "companies.view_company",
            )
        )

    def test_manager_can_change_company(self):
        self.assertTrue(
            has_internal_permission(
                self.manager,
                "companies.change_company",
            )
        )

    def test_employee_cannot_change_company(self):
        self.assertFalse(
            has_internal_permission(
                self.employee,
                "companies.change_company",
            )
        )

    def test_direct_permission_cannot_escalate_employee(self):
        permission = Permission.objects.get(
            content_type__app_label="monitoring",
            codename="review_propertymatch",
        )

        self.employee.user_permissions.add(permission)

        self.assertTrue(
            self.employee.has_perm(
                "monitoring.review_propertymatch"
            )
        )

        self.assertFalse(
            has_internal_permission(
                self.employee,
                "monitoring.review_propertymatch",
            )
        )

    def test_unmapped_action_denied(self):
        view = SimpleNamespace(action="destroy")

        self.assertFalse(
            InternalActionPermission().has_permission(
                self.request(self.manager, "DELETE"),
                view,
            )
        )

    def test_mapped_read_action_allowed(self):
        view = SimpleNamespace(
            action="list",
            internal_permission_map={
                "list": ["companies.view_company"]
            },
        )

        self.assertTrue(
            InternalActionPermission().has_permission(
                self.request(self.employee),
                view,
            )
        )

    def test_employee_approval_action_denied(self):
        view = SimpleNamespace(
            action="approve",
            internal_permission_map={
                "approve": [
                    "monitoring.review_propertymatch"
                ]
            },
        )

        self.assertFalse(
            InternalActionPermission().has_permission(
                self.request(self.employee, "POST"),
                view,
            )
        )
