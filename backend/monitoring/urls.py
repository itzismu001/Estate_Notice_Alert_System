from django.urls import path
from monitoring import views

app_name = "monitoring"

urlpatterns = [
    path(
        "dashboard/",
        views.company_dashboard,
        name="company-dashboard",
    ),

    path(
        "alerts/",
        views.company_alerts,
        name="company-alerts",
    ),

    path(
        "alerts/<int:alert_id>/read/",
        views.alert_read,
        name="alert-read",
    ),

    path(
        "alerts/<int:alert_id>/unread/",
        views.alert_unread,
        name="alert-unread",
    ),

    path(
        "reports/csv/",
        views.company_csv_report,
        name="company-csv-report",
    ),

    path(
        "reports/pdf/",
        views.company_pdf_report,
        name="company-pdf-report",
    ),

    path(
        "admin/dashboard/",
        views.admin_dashboard,
        name="admin-dashboard",
    ),

    path(
        "admin/matches/<int:match_id>/review/",
        views.admin_match_review,
        name="admin-match-review",
    ),
]


from monitoring import internal_reporting

urlpatterns += [
    path(
        "internal/summary/",
        internal_reporting.internal_monitoring_summary,
        name="internal-monitoring-summary",
    ),
    path(
        "internal/pending-reviews/",
        internal_reporting.internal_pending_reviews,
        name="internal-pending-reviews",
    ),
    path(
        "internal/companies/<int:company_id>/alerts/",
        internal_reporting.internal_company_alerts,
        name="internal-company-alerts",
    ),
    path(
        "internal/companies/<int:company_id>/deliveries/",
        internal_reporting.internal_company_deliveries,
        name="internal-company-deliveries",
    ),
]


urlpatterns += [
    path(
        "internal/reevaluations/",
        internal_reporting.internal_reevaluations,
        name="internal-reevaluations",
    ),
]


from monitoring import internal_reporting as reporting

REPORTING_CLASSES = {
    "internal-monitoring-summary": reporting.MonitoringSummaryView,
    "internal-pending-reviews": reporting.PendingMatchReviewsView,
    "internal-company-alerts": reporting.CompanyAlertsView,
    "internal-company-deliveries": reporting.CompanyDeliveriesView,
    "internal-reevaluations": reporting.MonitoringReevaluationsView,
}

urlpatterns = [
    path(
        str(entry.pattern),
        REPORTING_CLASSES[entry.name].as_view(),
        name=entry.name,
    )
    if getattr(entry, "name", None) in REPORTING_CLASSES
    else entry
    for entry in urlpatterns
]

urlpatterns += [
    path(
        "internal/overview/",
        reporting.MonitoringOverviewView.as_view(),
        name="internal-monitoring-overview",
    ),
    path(
        "internal/runs/",
        reporting.MonitoringRunsView.as_view(),
        name="internal-monitoring-runs",
    ),
    path(
        "internal/results/",
        reporting.MonitoringResultsView.as_view(),
        name="internal-monitoring-results",
    ),
]


urlpatterns += [
    path(
        "internal/schedules/",
        internal_reporting.InternalMonitoringScheduleListView.as_view(),
        name="internal-monitoring-schedules",
    ),
]
