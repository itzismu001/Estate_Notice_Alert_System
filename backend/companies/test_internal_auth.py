from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from companies.services.internal_roles import (
    MANAGER_GROUP,
    EMPLOYEE_GROUP,
    ROLE_OWNER,
    ROLE_MANAGER,
    ROLE_EMPLOYEE,
)
from django.core.cache import cache
from django.test import override_settings

from rest_framework.test import APITestCase, APIClient


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "internal-auth-tests",
        }
    }
)
class InternalAuthenticationTests(APITestCase):

    base = "/api/v1/internal/auth/"

    def setUp(self):

        cache.clear()
        self.addCleanup(cache.clear)

        User = get_user_model()

        self.password = "TestStaffPassword123!"

        self.staff = User.objects.create_user(
            username="staff",
            password=self.password,
            is_staff=True,
        )

        self.customer = User.objects.create_user(
            username="customer",
            password=self.password,
        )

        self.inactive = User.objects.create_user(
            username="inactive",
            password=self.password,
            is_staff=True,
            is_active=False,
        )

        self.manager_group = Group.objects.create(
            name=MANAGER_GROUP
        )

        self.employee_group = Group.objects.create(
            name=EMPLOYEE_GROUP
        )

        self.staff.groups.add(self.manager_group)
        self.inactive.groups.add(self.manager_group)

        self.client = APIClient(enforce_csrf_checks=True)

    def get_csrf(self):

        response = self.client.get(self.base + "csrf/")

        self.assertEqual(response.status_code, 200)

        return response.data["csrf_token"]

    def staff_login(self, username="staff", password=None):

        token = self.get_csrf()

        return self.client.post(
            self.base + "login/",
            {
                "username": username,
                "password": password or self.password,
            },
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

    def test_csrf_endpoint(self):

        self.assertTrue(self.get_csrf())

    def test_login_requires_csrf(self):

        response = self.client.post(
            self.base + "login/",
            {
                "username": "staff",
                "password": self.password,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_active_staff_login(self):

        response = self.staff_login()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["user"]["is_staff"])
        self.assertTrue(response.data["csrf_token"])

    def test_customer_login_denied(self):

        response = self.staff_login("customer")

        self.assertEqual(response.status_code, 401)

    def test_inactive_staff_denied(self):

        response = self.staff_login("inactive")

        self.assertEqual(response.status_code, 401)

    def test_incorrect_password(self):

        response = self.staff_login(
            password="incorrect-password"
        )

        self.assertEqual(response.status_code, 401)

    def test_anonymous_profile_denied(self):

        response = self.client.get(self.base + "me/")

        self.assertIn(response.status_code, [401, 403])

    def test_staff_profile(self):

        self.staff_login()

        response = self.client.get(self.base + "me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["user"]["username"], "staff"
        )

    def test_customer_session_cannot_access_profile(self):

        self.client.force_login(self.customer)

        response = self.client.get(self.base + "me/")

        self.assertEqual(response.status_code, 403)

    def test_logout(self):

        response = self.staff_login()

        token = response.data["csrf_token"]

        response = self.client.post(
            self.base + "logout/",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(response.status_code, 200)

        response = self.client.get(self.base + "me/")

        self.assertIn(response.status_code, [401, 403])

    def test_logout_requires_csrf(self):

        self.staff_login()

        response = self.client.post(
            self.base + "logout/"
        )

        self.assertEqual(response.status_code, 403)

    def test_login_throttle(self):

        token = self.get_csrf()

        for attempt in range(11):

            response = self.client.post(
                self.base + "login/",
                {
                    "username": "staff",
                    "password": "incorrect-password",
                },
                format="json",
                HTTP_X_CSRFTOKEN=token,
            )

            expected = 401 if attempt < 10 else 429

            self.assertEqual(
                response.status_code,
                expected,
            )

    def test_employee_login(self):
        employee = get_user_model().objects.create_user(
            username="employee",
            password=self.password,
            is_staff=True,
        )

        employee.groups.add(self.employee_group)

        response = self.staff_login("employee")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["user"]["role"],
            ROLE_EMPLOYEE,
        )

    def test_owner_login(self):
        get_user_model().objects.create_user(
            username="owner",
            password=self.password,
            is_staff=True,
            is_superuser=True,
        )

        response = self.staff_login("owner")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["user"]["role"],
            ROLE_OWNER,
        )

    def test_unassigned_staff_login_denied(self):
        get_user_model().objects.create_user(
            username="unassigned",
            password=self.password,
            is_staff=True,
        )

        response = self.staff_login("unassigned")

        self.assertEqual(response.status_code, 401)

    def test_conflicting_roles_denied(self):
        self.staff.groups.add(self.employee_group)

        response = self.staff_login()

        self.assertEqual(response.status_code, 401)

    def test_role_removed_blocks_existing_session(self):
        self.staff_login()

        self.staff.groups.clear()

        response = self.client.get(self.base + "me/")

        self.assertEqual(response.status_code, 403)

    def test_role_removed_session_can_logout(self):
        response = self.staff_login()
        token = response.data["csrf_token"]

        self.staff.groups.clear()

        response = self.client.post(
            self.base + "logout/",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(response.status_code, 200)

    def test_nonstaff_group_membership_denied(self):
        self.customer.groups.add(self.employee_group)

        response = self.staff_login("customer")

        self.assertEqual(response.status_code, 401)

    def test_role_changes_reflected_in_profile(self):
        response = self.staff_login()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["user"]["role"],
            ROLE_MANAGER,
        )

        self.staff.groups.set([self.employee_group])

        response = self.client.get(self.base + "me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["user"]["role"],
            ROLE_EMPLOYEE,
        )
