from rest_framework.request import Request

from types import SimpleNamespace

from django.contrib.auth.models import (
    User,
    AnonymousUser,
)

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from rest_framework.test import (
    APIClient,
    APIRequestFactory,
)

from rest_framework.authentication import (
    SessionAuthentication,
)

from notices.customer_permissions import (
    IsActiveCustomer,
)

from notices.api_throttles import (
    CustomerLoginThrottle,
    CustomerRegistrationThrottle,
    CustomerSearchThrottle,
)

from notices.customer_api import (
    CustomerNoticeSearchView,
    CustomerNoticeDetailView,
)


class CustomerSecurityTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.customer = User.objects.create_user(
            username="security_customer",
            password="EstateSecurity!9274",
        )

        cls.staff = User.objects.create_user(
            username="security_staff",
            is_staff=True,
        )

        cls.inactive = User.objects.create_user(
            username="security_inactive",
            is_active=False,
        )

    def setUp(self):

        cache.clear()

        self.client = APIClient()
        self.permission = IsActiveCustomer()

    def tearDown(self):

        cache.clear()

    def allowed(self, user):

        request = SimpleNamespace(user=user)

        return self.permission.has_permission(
            request,
            None,
        )

    def test_active_customer_allowed(self):

        self.assertTrue(
            self.allowed(self.customer)
        )

    def test_anonymous_blocked(self):

        self.assertFalse(
            self.allowed(AnonymousUser())
        )

    def test_inactive_customer_blocked(self):

        self.assertFalse(
            self.allowed(self.inactive)
        )

    def test_staff_blocked(self):

        self.assertFalse(
            self.allowed(self.staff)
        )

    def test_superuser_blocked(self):

        self.customer.is_superuser = True

        self.assertFalse(
            self.allowed(self.customer)
        )

    def test_customer_session_authentication(self):

        for view in (
            CustomerNoticeSearchView,
            CustomerNoticeDetailView,
        ):

            self.assertEqual(
                view.authentication_classes,
                [SessionAuthentication],
            )

    def test_staff_customer_search_blocked(self):

        self.client.force_authenticate(
            user=self.staff
        )

        response = self.client.post(
            reverse("customer-notice-search"),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_staff_customer_detail_blocked(self):

        self.client.force_authenticate(
            user=self.staff
        )

        response = self.client.get(
            reverse(
                "customer-notice-detail",
                args=[1],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_login_throttle(self):

        request = Request(
            APIRequestFactory().post(
                "/",
                REMOTE_ADDR="192.0.2.10",
            )
        )

        request.user = AnonymousUser()

        for _ in range(10):

            self.assertTrue(
                CustomerLoginThrottle()
                .allow_request(request, None)
            )

        self.assertFalse(
            CustomerLoginThrottle()
            .allow_request(request, None)
        )

    def test_registration_throttle(self):

        request = Request(
            APIRequestFactory().post(
                "/",
                REMOTE_ADDR="192.0.2.11",
            )
        )

        request.user = AnonymousUser()

        for _ in range(5):

            self.assertTrue(
                CustomerRegistrationThrottle()
                .allow_request(request, None)
            )

        self.assertFalse(
            CustomerRegistrationThrottle()
            .allow_request(request, None)
        )

    def test_search_throttle(self):

        request = SimpleNamespace(
            user=self.customer,
            META={"REMOTE_ADDR": "192.0.2.12"},
        )

        for _ in range(60):

            self.assertTrue(
                CustomerSearchThrottle()
                .allow_request(request, None)
            )

        self.assertFalse(
            CustomerSearchThrottle()
            .allow_request(request, None)
        )

    def test_search_throttle_isolated_by_user(self):

        first = SimpleNamespace(
            user=self.customer,
            META={"REMOTE_ADDR": "192.0.2.13"},
        )

        second = SimpleNamespace(
            user=self.staff,
            META={"REMOTE_ADDR": "192.0.2.13"},
        )

        for _ in range(60):

            CustomerSearchThrottle().allow_request(
                first,
                None,
            )

        self.assertFalse(
            CustomerSearchThrottle()
            .allow_request(first, None)
        )

        self.assertTrue(
            CustomerSearchThrottle()
            .allow_request(second, None)
        )
