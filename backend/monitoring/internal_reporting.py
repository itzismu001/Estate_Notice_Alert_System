from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.utils.cache import add_never_cache_headers

from rest_framework.response import Response

from matching.models import PropertyMatch
from monitoring.models import (
    CompanyAlert,
    MonitoringResult,
    MonitoringReevaluation,
    MonitoringRun,
)
from notifications.models import CompanyAlertDelivery

from monitoring.services.dashboard import (
    get_admin_monitoring_dashboard,
)


def require_permissions(user, *permissions):
    from companies.internal_permissions import (
        has_internal_permission,
    )

    if not all(
        has_internal_permission(user, permission)
        for permission in permissions
    ):
        raise PermissionDenied(
            "Reporting permission required."
        )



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

        if not 1 <= limit <= 100 or not 0 <= offset <= 100000:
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


def alert_validation_summary():
    from django.conf import settings
    from monitoring.models import AlertValidationState

    state = AlertValidationState.objects.filter(
        key="company-alerts"
    ).first()

    report = state.last_report if state else {}

    return {
        "configured_enabled": getattr(
            settings,
            "MONITORING_ALERT_VALIDATION_ENABLED",
            False,
        ),
        "initialized": state is not None,
        "completed_cycles": (
            state.completed_cycles if state else 0
        ),
        "last_checked_at": (
            state.last_checked_at if state else None
        ),
        "last_batch_status": report.get("status"),
        "last_batch_checked": report.get("checked", 0),
        "last_batch_failed": report.get("failed", 0),
    }


def internal_monitoring_summary(request):
    require_permissions(
        request.user,
        "monitoring.view_monitoringrun",
        "monitoring.view_monitoringresult",
        "matching.view_propertymatch",
        "monitoring.view_companyalert",
        "notifications.view_companyalertdelivery",
    )

    return private_response({
        "monitoring": get_admin_monitoring_dashboard(),
        "alert_validation": alert_validation_summary(),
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
        "deliveries": status_counts(
            CompanyAlertDelivery.objects.all()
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

    status = request.query_params.get("status")

    if status is not None:
        if status not in ("ACTIVE", "WITHDRAWN"):
            return Response(
                {"error": "Invalid alert status."},
                status=400,
            )

        alerts = alerts.filter(status=status)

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

    channel = request.query_params.get("channel")

    if channel is not None:
        if channel not in CompanyAlertDelivery.Channel.values:
            return Response(
                {"error": "Invalid delivery channel."},
                status=400,
            )

        deliveries = deliveries.filter(channel=channel)

    if request.query_params.get("preview") == "1":
        from types import SimpleNamespace
        from notifications.company_test_templates import build_test_email

        template = build_test_email(SimpleNamespace(pk="DEMO"))

        return private_response({
            "subject": template["subject"],
            "text": template["text"],
            "synthetic": True,
            "external_sending_enabled": False,
        })

    delivery_id = request.query_params.get("delivery_id")

    if delivery_id is not None:
        try:
            delivery_id = int(delivery_id)
            if not 1 <= delivery_id <= 9223372036854775807:
                raise ValueError
        except (ValueError, TypeError):
            return Response(
                {"error": "Invalid delivery ID."},
                status=400,
            )

        delivery = deliveries.filter(
            pk=delivery_id,
            channel=CompanyAlertDelivery.Channel.EMAIL,
        ).first()

        if delivery is None:
            return Response(
                {"error": "Email delivery not found."},
                status=404,
            )

        history = delivery.history.order_by("-created_at", "-pk")

        return private_response({
            "id": delivery.pk,
            "alert_id": delivery.alert_id,
            "channel": delivery.channel,
            "status": delivery.status,
            "recipient_registered": bool(delivery.recipient_address),
            "recipient_email": delivery.recipient_address,
            "provider_reference_present": bool(delivery.provider_message_id),
            "attempt_count": delivery.attempt_count,
            "max_attempts": delivery.max_attempts,
            "next_retry_at": delivery.next_retry_at,
            "sent_at": delivery.sent_at,
            "delivered_at": delivery.delivered_at,
            "created_at": delivery.created_at,
            "updated_at": delivery.updated_at,
            "failure_recorded": bool(delivery.error_message),
            "history_count": history.count(),
            "history": list(history.values(
                "id",
                "action",
                "previous_status",
                "new_status",
                "created_at",
            )[:100]),
            "external_sending_enabled": False,
        })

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


from rest_framework.views import APIView
from rest_framework.authentication import SessionAuthentication

from companies.internal_permissions import (
    InternalActionPermission,
    IsInternalManager,
)


class ReportingView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalActionPermission]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(
            request, response, *args, **kwargs
        )
        response["Cache-Control"] = "private, no-store"
        return response


def reporting_permissions(*permissions):
    return {
        "GET": permissions,
        "HEAD": permissions,
        "OPTIONS": permissions,
    }


class MonitoringSummaryView(ReportingView):
    permission_classes = [
        InternalActionPermission,
        IsInternalManager,
    ]

    internal_permission_map = reporting_permissions(
        "monitoring.view_monitoringrun",
        "monitoring.view_monitoringresult",
        "matching.view_propertymatch",
        "monitoring.view_companyalert",
        "notifications.view_companyalertdelivery",
    )

    def get(self, request):
        return internal_monitoring_summary(request)


class MonitoringOverviewView(ReportingView):
    internal_permission_map = reporting_permissions(
        "monitoring.view_monitoringrun",
    )

    def get(self, request):
        return private_response(
            get_admin_monitoring_dashboard()
        )


class PendingMatchReviewsView(ReportingView):
    internal_permission_map = reporting_permissions(
        "matching.view_propertymatch",
        "properties.view_property",
        "companies.view_company",
        "notices.view_notice",
    )

    def get(self, request):
        return internal_pending_reviews(request)


class CompanyAlertsView(ReportingView):
    internal_permission_map = reporting_permissions(
        "companies.view_company",
        "monitoring.view_companyalert",
    )

    def get(self, request, company_id):
        return internal_company_alerts(
            request, company_id
        )


class CompanyDeliveriesView(ReportingView):
    permission_classes = [
        InternalActionPermission,
        IsInternalManager,
    ]

    internal_permission_map = reporting_permissions(
        "companies.view_company",
        "notifications.view_companyalertdelivery",
    )

    def get(self, request, company_id):
        return internal_company_deliveries(
            request, company_id
        )


class MonitoringReevaluationsView(ReportingView):
    internal_permission_map = reporting_permissions(
        "monitoring.view_monitoringreevaluation",
        "monitoring.view_monitoringresult",
        "matching.view_propertymatch",
        "notices.view_notice",
        "properties.view_property",
        "companies.view_company",
    )

    def get(self, request):
        return internal_reevaluations(request)










class MonitoringRunsView(ReportingView):
    internal_permission_map = reporting_permissions(
        "monitoring.view_monitoringrun",
        "monitoring.view_monitoringschedule",
    )

    def get(self, request):
        queryset = MonitoringRun.objects.order_by(
            "-monitoring_date", "-pk"
        )

        status = request.query_params.get("status")

        if status:
            if status not in MonitoringRun.Status.values:
                return Response(
                    {"detail": "Invalid monitoring status."},
                    status=400,
                )

            queryset = queryset.filter(status=status)

        return paginated_response(
            request,
            queryset,
            (
                "id",
                "schedule__name",
                "expected_sources",
                "monitoring_date",
                "status",
                "total_documents",
                "completed_documents",
                "failed_documents",
                "total_properties",
                "processed_properties",
                "started_at",
                "completed_at",
                "total_candidates",
            ),
        )


class MonitoringResultsView(ReportingView):
    internal_permission_map = reporting_permissions(
        "monitoring.view_monitoringrun",
        "monitoring.view_monitoringresult",
        "properties.view_property",
        "companies.view_company",
    )

    def get(self, request):
        queryset = MonitoringResult.objects.order_by("-pk")

        for parameter, field in (
            ("run_id", "monitoring_run_id"),
            ("property_id", "property_id"),
            ("company_id", "property__company_id"),
        ):
            value = request.query_params.get(parameter)

            if value is not None:
                try:
                    value = int(value)

                    if not 1 <= value <= 9223372036854775807:
                        raise ValueError

                except (ValueError, TypeError):
                    return Response(
                        {"detail": f"Invalid {parameter}."},
                        status=400,
                    )

                queryset = queryset.filter(**{field: value})

        status = request.query_params.get("status")

        if status:
            if status not in MonitoringResult.Status.values:
                return Response(
                    {"detail": "Invalid result status."},
                    status=400,
                )

            queryset = queryset.filter(status=status)

        return paginated_response(
            request,
            queryset,
            (
                "id",
                "monitoring_run_id",
                "property_id",
                "property__property_code",
                "property__company_id",
                "status",
                "coverage_status",
                "notices_checked",
                "candidate_count",
                "matching_version",
                "processed_at",
            ),
        )


class InternalMonitoringScheduleListView(ReportingView):

    internal_permission_map = reporting_permissions(
        "monitoring.view_monitoringschedule",
    )

    def get(self, request):

        from monitoring.models import MonitoringSchedule

        require_permissions(
            request.user,
            "monitoring.view_monitoringschedule",
        )

        return paginated_response(
            request,
            MonitoringSchedule.objects.order_by("name", "pk"),
            [
                "id",
                "name",
                "monitoring_time",
                "timezone",
                "is_enabled",
                "updated_at",
            ],
        )
