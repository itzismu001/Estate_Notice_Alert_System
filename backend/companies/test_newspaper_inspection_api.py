from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase

from rest_framework.test import APIClient


class NewspaperInspectionAPITests(TestCase):

    base = "/api/v1/internal/"

    @classmethod
    def setUpTestData(cls):

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.employee = User.objects.create_user(
            username="inspection_employee",
            is_staff=True,
        )

        cls.manager = User.objects.create_user(
            username="inspection_manager",
            is_staff=True,
        )

        cls.customer = User.objects.create_user(
            username="inspection_customer",
        )

        cls.unassigned = User.objects.create_user(
            username="inspection_unassigned",
            is_staff=True,
        )

        cls.employee.groups.add(
            Group.objects.get(
                name="EstateGuard Employees"
            )
        )

        cls.manager.groups.add(
            Group.objects.get(
                name="EstateGuard Managers"
            )
        )

    def setUp(self):
        self.client = APIClient()

    def test_anonymous_denied(self):

        response = self.client.get(
            self.base + "newspapers/"
        )

        self.assertIn(
            response.status_code, [401, 403]
        )

    def test_customer_denied(self):

        self.client.force_login(self.customer)

        response = self.client.get(
            self.base + "newspapers/"
        )

        self.assertEqual(response.status_code, 403)

    def test_unassigned_staff_denied(self):

        self.client.force_login(self.unassigned)

        response = self.client.get(
            self.base + "newspapers/"
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_read_access(self):

        self.client.force_login(self.employee)

        for endpoint in [
            "newspapers/",
            "notices/",
            "collection-runs/",
        ]:

            response = self.client.get(
                self.base + endpoint
            )

            self.assertEqual(
                response.status_code,
                200,
                response.data,
            )

            self.assertIn("results", response.data)
            self.assertIn(
                "no-store",
                response["Cache-Control"],
            )

    def test_manager_read_access(self):

        self.client.force_login(self.manager)

        for endpoint in [
            "newspapers/",
            "notices/",
            "collection-runs/",
        ]:

            response = self.client.get(
                self.base + endpoint
            )

            self.assertEqual(
                response.status_code,
                200,
                response.data,
            )

    def test_employee_cannot_modify_newspapers(self):

        self.client.force_login(self.employee)

        response = self.client.post(
            self.base + "newspapers/",
            {"title": "Unauthorized"},
            format="json",
        )

        self.assertEqual(response.status_code, 405)

    def test_manager_cannot_delete_notice(self):

        self.client.force_login(self.manager)

        response = self.client.delete(
            self.base + "notices/1/"
        )

        self.assertEqual(response.status_code, 405)

    def test_invalid_document_id_rejected(self):

        self.client.force_login(self.employee)

        response = self.client.get(
            self.base + "notices/?document_id=invalid"
        )

        self.assertEqual(response.status_code, 400)

    def test_missing_document_returns_404(self):

        self.client.force_login(self.employee)

        response = self.client.get(
            self.base + "newspapers/999999999/"
        )

        self.assertEqual(response.status_code, 404)

    def test_missing_notice_returns_404(self):

        self.client.force_login(self.manager)

        response = self.client.get(
            self.base + "notices/999999999/entities/"
        )

        self.assertEqual(response.status_code, 404)

    def test_legacy_api_remains_restricted(self):

        self.client.force_login(self.employee)

        response = self.client.get(
            "/api/v1/documents/"
        )

        self.assertEqual(response.status_code, 403)

    def test_removed_permission_blocks_inspection(self):

        self.employee.groups.get(
            name="EstateGuard Employees"
        ).permissions.clear()

        self.client.force_login(self.employee)

        response = self.client.get(
            self.base + "newspapers/"
        )

        self.assertEqual(response.status_code, 403)
