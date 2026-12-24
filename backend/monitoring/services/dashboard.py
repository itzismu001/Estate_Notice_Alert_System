from django.db.models import Sum

from companies.models import CompanyMembership
from properties.models import Property
from monitoring.models import MonitoringRun, MonitoringResult

from monitoring.services.alert_access import (
    get_alert_user,
    get_company_alerts,
)


def get_company_dashboard(user):
    user = get_alert_user(user)

    company_ids = CompanyMembership.objects.filter(
        user=user,
        is_active=True,
        company__status="ACTIVE",
    ).values("company_id")

    properties = Property.objects.filter(
        company_id__in=company_ids
    )

    results = MonitoringResult.objects.filter(
        property__in=properties
    )

    alerts = get_company_alerts(user)

    return {
        "total_properties": properties.count(),

        "active_properties": properties.filter(
            monitoring_status="ACTIVE"
        ).count(),

        "paused_properties": properties.filter(
            monitoring_status="PAUSED"
        ).count(),

        "draft_properties": properties.filter(
            monitoring_status="DRAFT"
        ).count(),

        "archived_properties": properties.filter(
            monitoring_status="ARCHIVED"
        ).count(),

        "monitoring_results": results.count(),

        "candidate_results": results.filter(
            status="CANDIDATES_FOUND"
        ).count(),

        "incomplete_results": results.filter(
            status="INCOMPLETE"
        ).count(),

        "failed_results": results.filter(
            status="FAILED"
        ).count(),

        "total_alerts": alerts.count(),

        "unread_alerts": alerts.filter(
            is_read=False
        ).count(),

        "disclaimer": (
            "Monitoring results depend on available "
            "newspapers and verified evidence. "
            "Absence of alerts does not establish legal clearance."
        ),
    }


def get_admin_monitoring_dashboard():
    runs = MonitoringRun.objects.all()

    totals = runs.aggregate(
        documents=Sum("total_documents"),
        completed_documents=Sum("completed_documents"),
        failed_documents=Sum("failed_documents"),
        properties=Sum("processed_properties"),
        candidates=Sum("total_candidates"),
    )

    return {
        "total_runs": runs.count(),

        "running_runs": runs.filter(
            status="RUNNING"
        ).count(),

        "completed_runs": runs.filter(
            status="COMPLETED"
        ).count(),

        "partial_runs": runs.filter(
            status="PARTIAL"
        ).count(),

        "failed_runs": runs.filter(
            status="FAILED"
        ).count(),

        "pending_runs": runs.filter(
            status="PENDING"
        ).count(),

        **{
            key: value or 0
            for key, value in totals.items()
        },
    }
