import base64
from io import StringIO

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase

from rest_framework.exceptions import AuthenticationFailed

from companies.access_boundary import OwnerBasicAuthentication

from companies.services.internal_roles import (
    MANAGER_GROUP,
    EMPLOYEE_GROUP,
)


class AccessBoundaryTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.password = "ExampleTestPassword123!"

        cls.owner = User.objects.create_user(
            username="boundary_owner",
            password=cls.password,
            is_staff=True,
            is_superuser=True,
        )

        cls.manager = User.objects.create_user(
            username="boundary_manager",
            password=cls.password,
            is_staff=True,
        )

        cls.employee = User.objects.create_user(
            username="boundary_employee",
            password=cls.password,
            is_staff=True,
        )

        cls.unassigned = User.objects.create_user(
            username="boundary_unassigned",
            password=cls.password,
            is_staff=True,
        )

        cls.manager.groups.add(
            Group.objects.get(name=MANAGER_GROUP)
        )

        cls.employee.groups.add(
            Group.objects.get(name=EMPLOYEE_GROUP)
        )

    def test_middleware_enabled(self):
        self.assertIn(
            "companies.access_boundary."
            "InternalAccessBoundaryMiddleware",
            settings.MIDDLEWARE,
        )

    def test_basic_authentication_configuration(self):
        self.assertIn(
            "companies.access_boundary.OwnerBasicAuthentication",
            settings.REST_FRAMEWORK[
                "DEFAULT_AUTHENTICATION_CLASSES"
            ],
        )

    def test_owner_admin_allowed(self):
        self.client.force_login(self.owner)

        self.assertEqual(
            self.client.get("/admin/").status_code,
            200,
        )

    def test_manager_admin_denied(self):
        self.client.force_login(self.manager)

        self.assertEqual(
            self.client.get("/admin/").status_code,
            403,
        )

    def test_employee_admin_denied(self):
        self.client.force_login(self.employee)

        self.assertEqual(
            self.client.get("/admin/").status_code,
            403,
        )

    def test_unassigned_admin_denied(self):
        self.client.force_login(self.unassigned)

        self.assertEqual(
            self.client.get("/admin/").status_code,
            403,
        )

    def test_manager_secured_company_api_allowed(self):
        self.client.force_login(self.manager)

        self.assertEqual(
            self.client.get(
                "/api/v1/internal/companies/"
            ).status_code,
            200,
        )

    def test_employee_secured_company_api_allowed(self):
        self.client.force_login(self.employee)

        self.assertEqual(
            self.client.get(
                "/api/v1/internal/companies/"
            ).status_code,
            200,
        )

    def test_unassigned_company_api_denied(self):
        self.client.force_login(self.unassigned)

        self.assertEqual(
            self.client.get(
                "/api/v1/internal/companies/"
            ).status_code,
            403,
        )

    def test_employee_basic_authentication_denied(self):
        with self.assertRaises(AuthenticationFailed):
            OwnerBasicAuthentication().authenticate_credentials(
                self.employee.username,
                self.password,
            )

    def test_manager_basic_authentication_denied(self):
        with self.assertRaises(AuthenticationFailed):
            OwnerBasicAuthentication().authenticate_credentials(
                self.manager.username,
                self.password,
            )

    def test_unassigned_basic_authentication_denied(self):
        with self.assertRaises(AuthenticationFailed):
            OwnerBasicAuthentication().authenticate_credentials(
                self.unassigned.username,
                self.password,
            )

    def test_owner_basic_authentication_allowed(self):
        user, _ = (
            OwnerBasicAuthentication().authenticate_credentials(
                self.owner.username,
                self.password,
            )
        )

        self.assertEqual(user.pk, self.owner.pk)
