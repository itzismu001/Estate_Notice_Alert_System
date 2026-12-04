from django.contrib.auth import get_user_model
from django.urls import reverse

from rest_framework.test import APITestCase, APIClient


User = get_user_model()


class CustomerAuthenticationTests(APITestCase):

    def setUp(self):

        self.client = APIClient(
            enforce_csrf_checks=True
        )

        self.password = "SecureEstate!Test9274"

        self.payload = {
            "username": "estate_customer",
            "email": "customer@example.com",
            "password": self.password,
            "confirm_password": self.password,
        }

    def csrf(self):

        response = self.client.get(
            reverse("customer-csrf")
        )

        self.assertEqual(response.status_code, 200)

        return response.data["csrf_token"]

    def register(self):

        return self.client.post(
            reverse("customer-register"),
            self.payload,
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf(),
        )

    def login_user(self, username="estate_customer"):

        return self.client.post(
            reverse("customer-login"),
            {
                "username": username,
                "password": self.password,
            },
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf(),
        )

    def create_customer(self, **kwargs):

        return User.objects.create_user(
            username="estate_customer",
            password=self.password,
            **kwargs,
        )

    def test_registration(self):

        response = self.register()

        self.assertEqual(response.status_code, 201)

        user = User.objects.get(
            username="estate_customer"
        )

        self.assertTrue(
            user.check_password(self.password)
        )

        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

        self.assertNotIn(
            "password",
            response.data["user"],
        )

    def test_privilege_escalation_blocked(self):

        self.payload["is_staff"] = True
        self.payload["is_superuser"] = True

        response = self.register()

        self.assertEqual(response.status_code, 201)

        user = User.objects.get(
            username="estate_customer"
        )

        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_duplicate_username(self):

        self.create_customer()

        self.assertEqual(
            self.register().status_code,
            400,
        )

    def test_password_mismatch(self):

        self.payload["confirm_password"] = "DifferentPassword"

        self.assertEqual(
            self.register().status_code,
            400,
        )

    def test_short_password(self):

        self.payload["password"] = "123"
        self.payload["confirm_password"] = "123"

        self.assertEqual(
            self.register().status_code,
            400,
        )

    def test_registration_requires_csrf(self):

        response = self.client.post(
            reverse("customer-register"),
            self.payload,
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_login_and_profile(self):

        self.create_customer()

        response = self.login_user()

        self.assertEqual(response.status_code, 200)

        profile = self.client.get(
            reverse("customer-profile")
        )

        self.assertEqual(profile.status_code, 200)

        self.assertEqual(
            profile.data["username"],
            "estate_customer",
        )

    def test_invalid_credentials(self):

        response = self.login_user()

        self.assertEqual(response.status_code, 401)

    def test_inactive_customer_blocked(self):

        self.create_customer(is_active=False)

        self.assertEqual(
            self.login_user().status_code,
            401,
        )

    def test_staff_customer_login_blocked(self):

        self.create_customer(is_staff=True)

        self.assertEqual(
            self.login_user().status_code,
            401,
        )

    def test_login_requires_csrf(self):

        self.create_customer()

        response = self.client.post(
            reverse("customer-login"),
            {
                "username": "estate_customer",
                "password": self.password,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_anonymous_profile_blocked(self):

        response = self.client.get(
            reverse("customer-profile")
        )

        self.assertIn(
            response.status_code,
            (401, 403),
        )

    def test_logout(self):

        self.create_customer()

        login_response = self.login_user()

        self.assertEqual(
            login_response.status_code,
            200,
        )

        response = self.client.post(
            reverse("customer-logout"),
            {},
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf(),
        )

        self.assertEqual(response.status_code, 200)

        profile = self.client.get(
            reverse("customer-profile")
        )

        self.assertIn(
            profile.status_code,
            (401, 403),
        )

    def test_logout_requires_csrf(self):

        self.create_customer()

        self.assertEqual(
            self.login_user().status_code,
            200,
        )

        response = self.client.post(
            reverse("customer-logout"),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
