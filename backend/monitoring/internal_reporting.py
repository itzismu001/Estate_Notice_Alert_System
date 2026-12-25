from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.utils.cache import add_never_cache_headers

from rest_framework.authentication import SessionAuthentication
from rest_framework.views import APIView

from companies.internal_permissions import (
    IsInternalMember,
    has_internal_permission,
)
from rest_framework.response import Response

from matching.models import PropertyMatch
from monitoring.models import (
    CompanyAlert,
    MonitoringResult,
    MonitoringReevaluation,
)
from notifications.models import CompanyAlertDelivery

from monitoring.services.dashboard import (
    get_admin_monitoring_dashboard,
)


def require_permissions(user, *permissions):
    current = get_user_model().objects.filter(
        pk=user.pk,
        is_active=True,
        is_staff=True,
    ).first()

    if not current or not all(
        has_internal_permission(current, permission)
        for permission in permissions
    ):
        raise PermissionDenied


def private_response(data):
    response = Response(data)
    add_never_cache_headers(response)
    return response


def status_counts(queryset, field="status"):
    return {
        row[field]: row["total"]
        for row in queryset.order_by().values(field).annotate(
            total=Count("pk")
        )
    }


def paginated_response(request, queryset, fields):
    try:
        limit = int(request.query_params.get("limit", 50))
        offset = int(request.query_params.get("offset", 0))

        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError

    except ValueError:
        return Response(
            {"error": "Invalid pagination parameters"},
            status=400,
        )

    return private_response({
        "count": queryset.count(),
        "limit": limit,
        "offset": offset,
        "results": list(
            queryset.values(*fields)[offset:offset + limit]
        ),
    })


def internal_monitoring_summary(request):
    require_permissions(
        request.user,
        "monitoring.view_monitoringrun",
        "monitoring.view_monitoringresult",
        "matching.view_propertymatch",
        "monitoring.view_companyalert",
    )

    return private_response({
        "monitoring": get_admin_monitoring_dashboard(),
        "results": status_counts(
            MonitoringResult.objects.all()
        ),
        "coverage": status_counts(
            MonitoringResult.objects.all(),
            "coverage_status",
        ),
        "match_reviews": status_counts(
            PropertyMatch.objects.all(),
            "review_status",
        ),
        "alerts": status_counts(
            CompanyAlert.objects.all()
        ),
        "deliveries": (
            status_counts(CompanyAlertDelivery.objects.all())
            if has_internal_permission(
                request.user,
                "notifications.view_companyalertdelivery",
            )
            else None
        ),
        "disclaimer": (
            "Absence of alerts does not establish legal clearance."
        ),
    })


def internal_pending_reviews(request):
    require_permissions(
        request.user,
        "matching.view_propertymatch",
        "properties.view_property",
        "companies.view_company",
        "notices.view_notice",
    )

    matches = PropertyMatch.objects.filter(
        review_status__in=[
            "PENDING_REVIEW",
            "NEEDS_INFORMATION",
        ]
    ).order_by("created_at", "pk")

    return paginated_response(
        request,
        matches,
        [
            "id",
            "property_id",
            "property__property_code",
            "property__company_id",
            "property__company__name",
            "notice_id",
            "match_level",
            "match_score",
            "review_status",
            "created_at",
        ],
    )


def internal_company_alerts(request, company_id):
    require_permissions(
        request.user,
        "companies.view_company",
        "monitoring.view_companyalert",
    )

    alerts = CompanyAlert.objects.filter(
        company_id=company_id
    ).order_by("-created_at", "-pk")

    return paginated_response(
        request,
        alerts,
        [
            "id",
            "company_id",
            "match_id",
            "match__property__property_code",
            "title",
            "message",
            "status",
            "created_at",
        ],
    )


def internal_company_deliveries(request, company_id):
    require_permissions(
        request.user,
        "companies.view_company",
        "notifications.view_companyalertdelivery",
    )

    deliveries = CompanyAlertDelivery.objects.filter(
        alert__company_id=company_id
    ).order_by("-created_at", "-pk")

    return paginated_response(
        request,
        deliveries,
        [
            "id",
            "alert_id",
            "channel",
            "status",
            "attempt_count",
            "max_attempts",
            "next_retry_at",
            "sent_at",
            "delivered_at",
            "created_at",
            "updated_at",
        ],
    )


def internal_reevaluations(request):

    require_permissions(
        request.user,
        "monitoring.view_monitoringreevaluation",
        "monitoring.view_monitoringresult",
        "matching.view_propertymatch",
        "notices.view_notice",
    )

    jobs = MonitoringReevaluation.objects.all()

    status = request.query_params.get("status")

    if status:
        if status not in MonitoringReevaluation.Status.values:
            return Response(
                {"error": "Invalid reevaluation status"},
                status=400,
            )

        jobs = jobs.filter(status=status)

    return paginated_response(
        request,
        jobs.order_by("-created_at", "-pk"),
        [
            "id",
            "monitoring_result_id",
            "monitoring_result__monitoring_run_id",
            "monitoring_result__property__property_code",
            "monitoring_result__property__company_id",
            "notice_id",
            "association_review_id",
            "match_id",
            "status",
            "attempt_count",
            "started_at",
            "completed_at",
            "created_at",
            "updated_at",
        ],
    )


class InternalReportingView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsInternalMember]
    http_method_names = ["get", "head", "options"]


class InternalMonitoringSummaryView(InternalReportingView):
    def get(self, request):
        return internal_monitoring_summary(request)


class InternalPendingReviewsView(InternalReportingView):
    def get(self, request):
        return internal_pending_reviews(request)


class InternalCompanyAlertsView(InternalReportingView):
    def get(self, request, company_id):
        return internal_company_alerts(request, company_id)


class InternalCompanyDeliveriesView(InternalReportingView):
    def get(self, request, company_id):
        return internal_company_deliveries(request, company_id)


class InternalReevaluationsView(InternalReportingView):
    def get(self, request):
        return internal_reevaluations(request)


class InternalMonitoringRunListView(InternalReportingView):

    def get(self, request):

        from monitoring.models import MonitoringRun

        require_permissions(
            request.user,
            "monitoring.view_monitoringrun",
            "monitoring.view_monitoringschedule",
        )

        runs = MonitoringRun.objects.order_by(
            "-monitoring_date", "-pk"
        )

        return paginated_response(
            request,
            runs,
            [
                "id",
                "schedule__name",
                "monitoring_date",
                "status",
                "expected_sources",
                "total_documents",
                "completed_documents",
                "failed_documents",
                "total_properties",
                "processed_properties",
                "total_candidates",
                "started_at",
                "completed_at",
            ],
        )


class InternalMonitoringScheduleListView(InternalReportingView):

    def get(self, request):

        from monitoring.models import MonitoringSchedule

        require_permissions(
            request.user,
            "monitoring.view_monitoringschedule",
        )

        schedules = MonitoringSchedule.objects.order_by(
            "name", "pk"
        )

        return paginated_response(
            request,
            schedules,
            [
                "id",
                "name",
                "monitoring_time",
                "timezone",
                "is_enabled",
                "updated_at",
            ],
        )
