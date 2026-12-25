from django.urls import path

from companies.internal_auth import (
    InternalCSRFView,
    InternalLoginView,
    InternalLogoutView,
    InternalProfileView,
)

from companies.internal_registration import InternalRegistrationView

from companies.company_draft_api import (
    CompanyDraftListView,
    CompanyDraftDetailView,
    CompanyDraftActionView,
    CompanyDraftHistoryView,
)

from rest_framework.routers import DefaultRouter

from companies.internal_api import InternalCompanyViewSet
from companies.contact_api import InternalContactViewSet

router = DefaultRouter()

router.register(
    "companies",
    InternalCompanyViewSet,
    basename="internal-companies",
)

router.register(
    "contacts",
    InternalContactViewSet,
    basename="internal-contacts",
)

urlpatterns = [

    path("company-drafts/", CompanyDraftListView.as_view(),
         name="company-drafts"),
    path("company-drafts/<int:pk>/", CompanyDraftDetailView.as_view(),
         name="company-draft-detail"),
    path("company-drafts/<int:pk>/actions/", CompanyDraftActionView.as_view(),
         name="company-draft-actions"),
    path("company-drafts/<int:pk>/history/", CompanyDraftHistoryView.as_view(),
         name="company-draft-history"),

    path("auth/register/", InternalRegistrationView.as_view(),
         name="internal-register"),
    path("auth/csrf/", InternalCSRFView.as_view(),
         name="internal-csrf"),
    path("auth/login/", InternalLoginView.as_view(),
         name="internal-login"),
    path("auth/me/", InternalProfileView.as_view(),
         name="internal-profile"),
    path("auth/logout/", InternalLogoutView.as_view(),
         name="internal-logout"),
] + router.urls

from django.urls import include

urlpatterns += [
    path(
        "property-drafts/",
        include("properties.property_draft_urls"),
    ),
]

from django.urls import include

urlpatterns += [
    path("", include("companies.newspaper_urls")),
]

urlpatterns += [
    path("", include("companies.matching_urls")),
]

urlpatterns += [
    path("", include("companies.association_urls")),
]
