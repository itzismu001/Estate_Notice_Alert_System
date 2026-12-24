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
