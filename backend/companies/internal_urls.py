from django.urls import path

from companies.internal_auth import (
    InternalCSRFView,
    InternalLoginView,
    InternalLogoutView,
    InternalProfileView,
)

from rest_framework.routers import DefaultRouter

from companies.internal_api import InternalCompanyViewSet

router = DefaultRouter()

router.register(
    "companies",
    InternalCompanyViewSet,
    basename="internal-companies",
)

urlpatterns = [
    path("auth/csrf/", InternalCSRFView.as_view(),
         name="internal-csrf"),
    path("auth/login/", InternalLoginView.as_view(),
         name="internal-login"),
    path("auth/me/", InternalProfileView.as_view(),
         name="internal-profile"),
    path("auth/logout/", InternalLogoutView.as_view(),
         name="internal-logout"),
] + router.urls
