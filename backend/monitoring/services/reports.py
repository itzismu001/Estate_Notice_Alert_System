import csv
from io import StringIO, BytesIO
from xml.sax.saxutils import escape

from companies.models import CompanyMembership

from monitoring.models import MonitoringResult
from monitoring.services.alert_access import get_alert_user


REPORT_HEADERS = [
    "Monitoring Date",
    "Property Code",
    "Project Name",
    "Coverage",
    "Result Status",
    "Notices Checked",
    "Candidates Recorded",
    "Summary",
]


DISCLAIMER = (
    "Monitoring depends on available newspaper coverage "
    "and verified evidence. No candidate or alert does "
    "not establish legal clearance."
)


def get_company_report_rows(
    user,
    start_date=None,
    end_date=None,
):
    user = get_alert_user(user)

    company_ids = CompanyMembership.objects.filter(
        user=user,
        is_active=True,
        company__status="ACTIVE",
    ).values("company_id")

    results = MonitoringResult.objects.filter(
        property__company_id__in=company_ids
    ).select_related(
        "property",
        "monitoring_run",
    )

    if start_date:
        results = results.filter(
            monitoring_run__monitoring_date__gte=start_date
        )

    if end_date:
        results = results.filter(
            monitoring_run__monitoring_date__lte=end_date
        )

    rows = []

    for result in results.order_by(
        "-monitoring_run__monitoring_date", "pk"
    ):
        rows.append([
            str(result.monitoring_run.monitoring_date),
            result.property.property_code,
            result.property.project_name,
            result.coverage_status,
            result.status,
            result.notices_checked,
            result.candidate_count,
            result.result_summary,
        ])

    return rows


def safe_csv_value(value):
    if isinstance(value, str):
        if value.lstrip().startswith(
            ("=", "+", "-", "@", "\t", "\r", "\n")
        ):
            return "'" + value

    return value


def generate_company_csv(
    user,
    start_date=None,
    end_date=None,
):
    rows = get_company_report_rows(
        user,
        start_date,
        end_date,
    )

    output = StringIO()

    writer = csv.writer(output)

    writer.writerow(REPORT_HEADERS)

    for row in rows:
        writer.writerow([
            safe_csv_value(value)
            for value in row
        ])

    writer.writerow([])
    writer.writerow([DISCLAIMER])

    return output.getvalue()


def generate_company_pdf(
    user,
    start_date=None,
    end_date=None,
):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import (
        SimpleDocTemplate,
        Paragraph,
        Spacer,
        LongTable,
        TableStyle,
    )

    rows = get_company_report_rows(
        user,
        start_date,
        end_date,
    )

    output = BytesIO()

    document = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        leftMargin=25,
        rightMargin=25,
        topMargin=30,
        bottomMargin=30,
    )

    styles = getSampleStyleSheet()

    body = styles["BodyText"].clone("ReportCell")
    body.fontSize = 8
    body.leading = 11

    story = [
        Paragraph(
            "Estate Notice Alert System",
            styles["Title"],
        ),

        Paragraph(
            "Company Monitoring Report",
            styles["Heading2"],
        ),

        Paragraph(
            escape(
                f"Period: {start_date or 'All dates'} "
                f"to {end_date or 'Latest available'}"
            ),
            styles["Normal"],
        ),

        Spacer(1, 12),
    ]

    table_data = [
        [
            Paragraph(escape(header), body)
            for header in REPORT_HEADERS
        ]
    ]

    for row in rows:
        table_data.append([
            Paragraph(
                escape(str(value)),
                body,
            )
            for value in row
        ])

    table = LongTable(
        table_data,
        repeatRows=1,
        colWidths=[
            75, 75, 100, 70,
            95, 65, 65, 230,
        ],
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0),
         colors.lightgrey),

        ("GRID", (0, 0), (-1, -1),
         0.4, colors.grey),

        ("VALIGN", (0, 0), (-1, -1),
         "TOP"),

        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.whitesmoke]),
    ]))

    story.append(table)

    story.append(Spacer(1, 15))

    story.append(
        Paragraph(
            escape(DISCLAIMER),
            styles["Normal"],
        )
    )

    document.build(story)

    return output.getvalue()
