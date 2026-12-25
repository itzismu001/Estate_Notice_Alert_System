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
        internal_reporting.InternalMonitoringSummaryView.as_view(),
        name="internal-monitoring-summary",
    ),
    path(
        "internal/pending-reviews/",
        internal_reporting.InternalPendingReviewsView.as_view(),
        name="internal-pending-reviews",
    ),
    path(
        "internal/companies/<int:company_id>/alerts/",
        internal_reporting.InternalCompanyAlertsView.as_view(),
        name="internal-company-alerts",
    ),
    path(
        "internal/companies/<int:company_id>/deliveries/",
        internal_reporting.InternalCompanyDeliveriesView.as_view(),
        name="internal-company-deliveries",
    ),
]


urlpatterns += [
    path(
        "internal/reevaluations/",
        internal_reporting.InternalReevaluationsView.as_view(),
        name="internal-reevaluations",
    ),
]


urlpatterns += [
    path(
        "internal/runs/",
        internal_reporting.InternalMonitoringRunListView.as_view(),
        name="internal-monitoring-runs",
    ),
    path(
        "internal/schedules/",
        internal_reporting.InternalMonitoringScheduleListView.as_view(),
        name="internal-monitoring-schedules",
    ),
]
