from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import TestCase

from rest_framework.test import (
    APIRequestFactory,
    force_authenticate,
)

from companies.services.internal_roles import (
    MANAGER_GROUP,
    EMPLOYEE_GROUP,
)

from properties.portfolio_api import (
    Companies,
    Properties,
    PropertyDetail,
    Monitoring,
)


class RolePropertyAPITests(TestCase):

    @classmethod
    def setUpTestData(cls):
        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.manager = User.objects.create_user(
            username="property_manager",
            is_staff=True,
        )

        cls.employee = User.objects.create_user(
            username="property_employee",
            is_staff=True,
        )

        cls.unassigned = User.objects.create_user(
            username="property_unassigned",
            is_staff=True,
        )

        cls.manager.groups.add(
            Group.objects.get(name=MANAGER_GROUP)
        )

        cls.employee.groups.add(
            Group.objects.get(name=EMPLOYEE_GROUP)
        )

    def setUp(self):
        self.factory = APIRequestFactory()

    def request(self, view, user, method="GET",
                data=None, **kwargs):

        request = getattr(
            self.factory, method.lower()
        )(
            "/",
            data=data or {},
            format="json",
        )

        force_authenticate(request, user=user)

        return view.as_view()(request, **kwargs)

    def test_employee_property_list(self):
        response = self.request(
            Properties, self.employee
        )

        self.assertEqual(response.status_code, 200)

    def test_employee_company_list(self):
        response = self.request(
            Companies, self.employee
        )

        self.assertEqual(response.status_code, 200)

    def test_employee_property_creation_denied(self):
        response = self.request(
            Properties, self.employee, "POST"
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_property_update_denied(self):
        response = self.request(
            PropertyDetail,
            self.employee,
            "PATCH",
            data={"project_name": "Unauthorized"},
            pk=999999,
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_monitoring_activation_denied(self):
        response = self.request(
            Monitoring,
            self.employee,
            "POST",
            pk=999999,
            action="activate",
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_monitoring_pause_denied(self):
        response = self.request(
            Monitoring,
            self.employee,
            "POST",
            pk=999999,
            action="pause",
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_direct_permission_escalation_denied(self):
        self.employee.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="properties",
                codename="change_property",
            )
        )

        response = self.request(
            Monitoring,
            self.employee,
            "POST",
            pk=999999,
            action="activate",
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_property_list(self):
        response = self.request(
            Properties, self.manager
        )

        self.assertEqual(response.status_code, 200)

    def test_manager_direct_property_creation_denied(self):
        response = self.request(
            Properties, self.manager, "POST"
        )

        self.assertEqual(response.status_code, 403)

    def test_owner_direct_property_creation_reaches_validation(self):
        owner = get_user_model().objects.create_user(
            username="property_system_owner",
            is_staff=True,
            is_superuser=True,
        )

        response = self.request(
            Properties, owner, "POST"
        )

        self.assertEqual(response.status_code, 400)

    def test_unassigned_staff_denied(self):
        response = self.request(
            Properties, self.unassigned
        )

        self.assertEqual(response.status_code, 403)
