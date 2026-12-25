from django.contrib.auth import get_user_model
from django.contrib.auth.models import (
    AnonymousUser,
    Group,
    Permission,
)
from django.test import TestCase

from companies.services.internal_roles import (
    ROLE_OWNER,
    ROLE_MANAGER,
    ROLE_EMPLOYEE,
    MANAGER_GROUP,
    EMPLOYEE_GROUP,
    MANAGER_PERMISSIONS,
    EMPLOYEE_PERMISSIONS,
    get_internal_role,
)


class InternalRoleTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.manager_group = Group.objects.create(
            name=MANAGER_GROUP
        )

        cls.employee_group = Group.objects.create(
            name=EMPLOYEE_GROUP
        )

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

        cls.customer = User.objects.create_user(
            username="customer",
            is_staff=False,
        )

        cls.unassigned = User.objects.create_user(
            username="unassigned",
            is_staff=True,
        )

        cls.manager.groups.add(cls.manager_group)
        cls.employee.groups.add(cls.employee_group)

    def test_owner_role(self):
        self.assertEqual(
            get_internal_role(self.owner),
            ROLE_OWNER,
        )

    def test_manager_role(self):
        self.assertEqual(
            get_internal_role(self.manager),
            ROLE_MANAGER,
        )

    def test_employee_role(self):
        self.assertEqual(
            get_internal_role(self.employee),
            ROLE_EMPLOYEE,
        )

    def test_anonymous_denied(self):
        self.assertIsNone(
            get_internal_role(AnonymousUser())
        )

    def test_unassigned_staff_denied(self):
        self.assertIsNone(
            get_internal_role(self.unassigned)
        )

    def test_customer_with_group_denied(self):
        self.customer.groups.add(self.employee_group)

        self.assertIsNone(
            get_internal_role(self.customer)
        )

    def test_inactive_account_denied(self):
        self.manager.is_active = False

        self.assertIsNone(
            get_internal_role(self.manager)
        )

    def test_conflicting_roles_denied(self):
        self.employee.groups.add(self.manager_group)

        self.assertIsNone(
            get_internal_role(self.employee)
        )

    def test_employee_read_only_policy(self):
        for permission in EMPLOYEE_PERMISSIONS:
            codename = permission.split(".", 1)[1]

            self.assertTrue(
                codename.startswith("view_")
                or permission ==
                    "property_files.download_propertydocument"
            )

    def test_manager_inherits_employee_permissions(self):
        self.assertTrue(
            EMPLOYEE_PERMISSIONS < MANAGER_PERMISSIONS
        )

    def test_no_delete_or_auth_permissions(self):
        for permission in MANAGER_PERMISSIONS:
            app, codename = permission.split(".", 1)

            self.assertNotEqual(app, "auth")
            self.assertFalse(codename.startswith("delete_"))

    def test_approval_permissions_manager_only(self):
        permissions = {
            "matching.verify_schedule_associations",
            "monitoring.verify_notice_associations",
            "monitoring.review_propertymatch",
        }

        self.assertTrue(
            permissions.issubset(MANAGER_PERMISSIONS)
        )

        self.assertTrue(
            permissions.isdisjoint(EMPLOYEE_PERMISSIONS)
        )

    def test_all_configured_permissions_exist(self):
        available = {
            f"{app}.{codename}"
            for app, codename in Permission.objects.values_list(
                "content_type__app_label",
                "codename",
            )
        }

        missing = MANAGER_PERMISSIONS - available

        self.assertFalse(
            missing,
            f"Missing permissions: {sorted(missing)}"
        )
