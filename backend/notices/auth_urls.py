from django.urls import path

from notices.auth_api import (
    CustomerCSRFView,
    CustomerRegistrationView,
    CustomerLoginView,
    CustomerLogoutView,
    CustomerProfileView,
)


urlpatterns = [
    path(
        "customer/auth/csrf/",
        CustomerCSRFView.as_view(),
        name="customer-csrf",
    ),
    path(
        "customer/auth/register/",
        CustomerRegistrationView.as_view(),
        name="customer-register",
    ),
    path(
        "customer/auth/login/",
        CustomerLoginView.as_view(),
        name="customer-login",
    ),
    path(
        "customer/auth/logout/",
        CustomerLogoutView.as_view(),
        name="customer-logout",
    ),
    path(
        "customer/auth/me/",
        CustomerProfileView.as_view(),
        name="customer-profile",
    ),
]
