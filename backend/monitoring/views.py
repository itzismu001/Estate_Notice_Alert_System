from datetime import date

from django.core.exceptions import (
    PermissionDenied,
    ValidationError,
    ObjectDoesNotExist,
)
from django.http import HttpResponse
from django.contrib.auth import get_user_model

from rest_framework.decorators import (
    api_view,
    permission_classes,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from monitoring.services.dashboard import (
    get_company_dashboard,
    get_admin_monitoring_dashboard,
)
from monitoring.services.alert_access import (
    get_company_alerts,
    mark_alert_as_read,
    mark_alert_as_unread,
)
from monitoring.services.reports import (
    generate_company_csv,
    generate_company_pdf,
)
from monitoring.services.match_review import (
    review_property_match,
)


def require_admin(user):
    current = get_user_model().objects.filter(
        pk=user.pk,
        is_active=True,
        is_staff=True,
    ).first()

    if not current or not current.has_perm(
        "monitoring.view_monitoringrun"
    ):
        raise PermissionDenied


def parse_report_dates(request):
    start = request.query_params.get("start_date")
    end = request.query_params.get("end_date")

    try:
        start = date.fromisoformat(start) if start else None
        end = date.fromisoformat(end) if end else None
    except ValueError:
        raise ValidationError("Use YYYY-MM-DD date format")

    if start and end and start > end:
        raise ValidationError("Invalid date range")

    return start, end


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def company_dashboard(request):
    return Response(
        get_company_dashboard(request.user)
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def company_alerts(request):
    alerts = get_company_alerts(request.user)

    return Response(list(alerts.values(
        "id",
        "company_id",
        "match_id",
        "title",
        "message",
        "status",
        "is_read",
        "created_at",
    )))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def alert_read(request, alert_id):
    return Response(
        mark_alert_as_read(
            user=request.user,
            alert_id=alert_id,
        )
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def alert_unread(request, alert_id):
    return Response(
        mark_alert_as_unread(
            user=request.user,
            alert_id=alert_id,
        )
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def company_csv_report(request):
    try:
        start, end = parse_report_dates(request)

        content = generate_company_csv(
            request.user, start, end
        )

    except ValidationError as exc:
        return Response(
            {"error": exc.messages},
            status=400,
        )

    response = HttpResponse(
        content,
        content_type="text/csv; charset=utf-8",
    )

    response["Content-Disposition"] = (
        'attachment; filename="monitoring-report.csv"'
    )

    response["Cache-Control"] = "private, no-store"

    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def company_pdf_report(request):
    try:
        start, end = parse_report_dates(request)

        content = generate_company_pdf(
            request.user, start, end
        )

    except ValidationError as exc:
        return Response(
            {"error": exc.messages},
            status=400,
        )

    response = HttpResponse(
        content,
        content_type="application/pdf",
    )

    response["Content-Disposition"] = (
        'attachment; filename="monitoring-report.pdf"'
    )

    response["Cache-Control"] = "private, no-store"

    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def admin_dashboard(request):
    require_admin(request.user)

    return Response(
        get_admin_monitoring_dashboard()
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def admin_match_review(request, match_id):
    require_admin(request.user)

    try:
        result = review_property_match(
            match_id=match_id,
            administrator=request.user,
            decision=request.data.get("decision"),
            remarks=request.data.get("remarks"),
            expected_status=request.data.get(
                "expected_status"
            ),
        )

    except ValidationError as exc:
        return Response(
            {"error": exc.messages},
            status=400,
        )

    except ObjectDoesNotExist:
        return Response(
            {"error": "Match not found"},
            status=404,
        )

    return Response(result)
