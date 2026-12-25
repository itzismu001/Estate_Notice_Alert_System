from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from companies.services.internal_roles import MANAGER_GROUP
from rest_framework.test import APITestCase, APIClient

from companies.models import Company, CompanyMembership


class InternalCompanyAPITests(APITestCase):

    url = "/api/v1/internal/companies/"

    def setUp(self):

        User = get_user_model()

        self.admin = User.objects.create_superuser(
            username="internal_admin",
            password="TestPassword123!",
        )

        self.customer = User.objects.create_user(
            username="customer",
            password="TestPassword123!",
        )

        self.staff = User.objects.create_user(
            username="staff",
            password="TestPassword123!",
            is_staff=True,
        )

        group, _ = Group.objects.get_or_create(
            name=MANAGER_GROUP
        )

        self.staff.groups.add(group)

        self.payload = {
            "company_code": "cmp001",
            "name": "Skyline Developers Pvt Ltd",
            "contact_person": "Demo Contact",
            "email": "contact@example.com",
            "phone": "+919876543210",
            "address": "Demo Office",
            "city": "Bengaluru",
            "postal_code": "560001",
        }

    def login_admin(self):
        self.client.force_authenticate(user=self.admin)

    def create_company(self):
        self.login_admin()
        return self.client.post(
            self.url, self.payload, format="json"
        )

    def test_anonymous_denied(self):

        response = self.client.get(self.url)

        self.assertIn(response.status_code, [401, 403])

    def test_customer_denied(self):

        self.client.force_authenticate(user=self.customer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, 403)

    def test_staff_without_permission_denied(self):

        self.client.force_authenticate(user=self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_staff_view_permission(self):

        permission = Permission.objects.get(
            content_type__app_label="companies",
            codename="view_company",
        )

        self.staff.user_permissions.add(permission)

        self.client.force_authenticate(user=self.staff)

        self.assertEqual(
            self.client.get(self.url).status_code, 200
        )

        self.assertEqual(
            self.client.post(
                self.url, self.payload, format="json"
            ).status_code,
            403,
        )

    def test_create_without_customer_account(self):

        response = self.create_company()

        self.assertEqual(
            response.status_code, 201, response.data
        )

        company = Company.objects.get()

        self.assertEqual(company.company_code, "CMP001")
        self.assertEqual(company.created_by, self.admin)
        self.assertEqual(
            CompanyMembership.objects.count(), 0
        )

    def test_duplicate_company_code(self):

        self.create_company()

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Company.objects.count(), 1)

    def test_invalid_email(self):

        self.login_admin()
        self.payload["email"] = "invalid-email"

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_phone(self):

        self.login_admin()
        self.payload["phone"] = "abc123"

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, 400)

    def test_list_and_search(self):

        self.create_company()

        response = self.client.get(
            self.url, {"search": "Skyline"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_deactivate_company(self):

        response = self.create_company()

        company_id = response.data["id"]

        response = self.client.patch(
            f"{self.url}{company_id}/",
            {"status": "INACTIVE"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            Company.objects.get(pk=company_id).status,
            "INACTIVE",
        )

    def test_delete_not_supported(self):

        response = self.create_company()

        company_id = response.data["id"]

        response = self.client.delete(
            f"{self.url}{company_id}/"
        )

        self.assertEqual(response.status_code, 405)
        self.assertEqual(Company.objects.count(), 1)

    def test_created_by_cannot_be_spoofed(self):

        self.login_admin()

        self.payload["created_by"] = self.customer.pk

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            Company.objects.get().created_by,
            self.admin,
        )

    def test_session_post_requires_csrf(self):

        client = APIClient(enforce_csrf_checks=True)

        client.force_login(self.admin)

        response = client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Company.objects.count(), 0)
