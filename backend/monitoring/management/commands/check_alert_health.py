import json

from django.core.management.base import BaseCommand
from django.db.models import Count, F

from monitoring.models import (
    CompanyAlert,
    AlertHistory,
    AlertValidationState,
)


class Command(BaseCommand):
    help = "Inspect company alert health without changing records."

    def handle(self, *args, **options):
        alerts = CompanyAlert.objects.all()

        active = alerts.filter(status="ACTIVE")

        report = {
            "read_only": True,
            "total_alerts": alerts.count(),
            "active_alerts": active.count(),
            "withdrawn_alerts": alerts.filter(
                status="WITHDRAWN"
            ).count(),
            "active_unconfirmed_matches": active.exclude(
                match__review_status="CONFIRMED"
            ).count(),
            "active_unapproved_notices": active.exclude(
                match__notice__status="APPROVED"
            ).count(),
            "inactive_companies": active.exclude(
                company__status="ACTIVE"
            ).count(),
            "inactive_properties": active.exclude(
                match__property__monitoring_status="ACTIVE"
            ).count(),
            "company_mismatches": active.exclude(
                company_id=F("match__property__company_id")
            ).count(),
            "conflicting_matches": active.filter(
                match__match_level="CONFLICT"
            ).count(),
            "duplicate_match_groups": (
                alerts.values("match_id")
                .annotate(total=Count("pk"))
                .filter(total__gt=1)
                .count()
            ),
            "history_records": AlertHistory.objects.count(),
        }

        state = AlertValidationState.objects.filter(
            key="company-alerts"
        ).first()

        report["periodic_validation"] = {
            "initialized": state is not None,
            "cursor": state.cursor if state else 0,
            "completed_cycles": (
                state.completed_cycles if state else 0
            ),
            "last_checked_at": (
                state.last_checked_at if state else None
            ),
            "last_report": (
                state.last_report if state else {}
            ),
        }

        self.stdout.write(
            json.dumps(report, indent=2, default=str)
        )
