"""Access boundary for EstateGuard internal accounts."""

from django.http import JsonResponse

from rest_framework.authentication import BasicAuthentication
from rest_framework.exceptions import AuthenticationFailed

from companies.services.internal_roles import (
    ROLE_OWNER,
    ROLE_MANAGER,
    ROLE_EMPLOYEE,
    get_internal_role,
)


AUTH_VIEWS = frozenset({
    ("companies.internal_registration", "InternalRegistrationView"),
    ("companies.internal_auth", "InternalCSRFView"),
    ("companies.internal_auth", "InternalLoginView"),
    ("companies.internal_auth", "InternalProfileView"),
    ("companies.internal_auth", "InternalLogoutView"),
})


SECURED_VIEWS = frozenset({
    ("companies.collection_catalog", "InternalCollectionSchedules"),
    ("companies.collection_catalog", "InternalSourceCatalog"),
    ("monitoring.internal_reporting", "InternalMonitoringScheduleListView"),
    ("monitoring.internal_reporting", "MonitoringSummaryView"),
    ("monitoring.internal_reporting", "MonitoringOverviewView"),
    ("monitoring.internal_reporting", "MonitoringRunsView"),
    ("monitoring.internal_reporting", "MonitoringResultsView"),
    ("monitoring.internal_reporting", "PendingMatchReviewsView"),
    ("monitoring.internal_reporting", "CompanyAlertsView"),
    ("monitoring.internal_reporting", "CompanyDeliveriesView"),
    ("monitoring.internal_reporting", "MonitoringReevaluationsView"),
    ("companies.association_api", "ScheduleAssociationView"),
    ("companies.matching_api", "PropertyMatchListView"),
    ("companies.manual_matching_api", "ManualMatchingView"),
    ("companies.matching_api", "PropertyMatchDetailView"),
    ("companies.matching_api", "PropertyMatchEvidenceView"),
    ("companies.matching_api", "PropertyMatchHistoryView"),
    ("companies.matching_api", "PropertyMatchReviewView"),
    ("companies.newspaper_review_api", "InternalNoticeCropView"),
    ("companies.newspaper_review_api", "InternalNoticeReviewView"),
    ("companies.secondary_ocr_api", "InternalSecondaryOCRPreviewView"),
    ("companies.identifier_correction_api", "InternalIdentifierCorrectionView"),
    ("companies.newspaper_api", "InternalCollectionListView"),
    ("companies.newspaper_collection_api", "InternalCollectExtractView"),
    ("companies.newspaper_api", "InternalNewspaperListView"),
    ("companies.newspaper_api", "InternalNewspaperDetailView"),
    ("companies.newspaper_api", "InternalNewspaperPagesView"),
    ("companies.newspaper_api", "InternalNewspaperPageDetailView"),
    ("companies.newspaper_api", "InternalNewspaperJobsView"),
    ("companies.newspaper_api", "InternalNoticeListView"),
    ("companies.newspaper_api", "InternalNoticeDetailView"),
    ("companies.newspaper_api", "InternalNoticeRelatedView"),
    ("properties.property_draft_api", "PropertyDraftListView"),
    ("properties.property_draft_api", "PropertyDraftDetailView"),
    ("properties.property_draft_api", "PropertyDraftSubmitView"),
    ("properties.property_draft_api", "PropertyDraftReviewView"),
    ("properties.property_draft_api", "PropertyDraftDocumentsView"),
    ("properties.property_draft_api", "PropertyDraftDocumentRemoveView"),
    ("properties.property_draft_api", "PropertyDraftDocumentDownloadView"),
    ("properties.property_draft_api", "PropertyDraftHistoryView"),

    ("companies.company_draft_api", "CompanyDraftListView"),
    ("companies.company_draft_api", "CompanyDraftDetailView"),
    ("companies.company_draft_api", "CompanyDraftActionView"),
    ("companies.company_draft_api", "CompanyDraftHistoryView"),

    ("companies.internal_api", "InternalCompanyViewSet"),
    ("companies.contact_api", "InternalContactViewSet"),

    ("properties.portfolio_api", "Companies"),
    ("properties.portfolio_api", "Properties"),
    ("properties.portfolio_api", "PropertyDetail"),
    ("properties.portfolio_api", "Monitoring"),
})


class InternalAccessBoundaryMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(
        self, request, view_func, view_args, view_kwargs
    ):
        user = request.user

        if not user.is_authenticated or not user.is_staff:
            return None

        role = get_internal_role(user)

        if role == ROLE_OWNER:
            return None

        view_class = getattr(view_func, "cls", None)

        view_key = (
            getattr(view_class, "__module__", ""),
            getattr(view_class, "__name__", ""),
        )

        if view_key in AUTH_VIEWS:
            return None

        if (
            role in {ROLE_MANAGER, ROLE_EMPLOYEE}
            and view_key in SECURED_VIEWS
        ):
            return None

        return JsonResponse(
            {
                "detail": (
                    "This operation is not available "
                    "for your EstateGuard role."
                ),
            },
            status=403,
            headers={"Cache-Control": "no-store"},
        )


class OwnerBasicAuthentication(BasicAuthentication):
    """Restrict staff Basic authentication to System Owners."""

    def authenticate_credentials(
        self, userid, password, request=None
    ):
        user, auth = super().authenticate_credentials(
            userid,
            password,
            request=request,
        )

        if user.is_staff and get_internal_role(user) != ROLE_OWNER:
            raise AuthenticationFailed(
                "Basic authentication is unavailable "
                "for this internal account."
            )

        return user, auth
