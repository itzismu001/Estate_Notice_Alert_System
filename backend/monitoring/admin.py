from django.contrib import admin

from .models import (
    MonitoringSchedule,
    MonitoringRun,
    MonitoringRunDocument,
    MonitoringResult,
)


@admin.register(MonitoringSchedule)
class MonitoringScheduleAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "monitoring_time",
        "timezone",
        "is_enabled",
        "updated_at",
    )

    list_filter = ("is_enabled", "timezone")

    search_fields = ("name",)

    filter_horizontal = ("sources",)

    readonly_fields = (
        "created_at",
        "updated_at",
    )


class MonitoringHistoryAdmin(admin.ModelAdmin):

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MonitoringRun)
class MonitoringRunAdmin(MonitoringHistoryAdmin):

    list_display = (
        "id",
        "schedule",
        "monitoring_date",
        "status",
        "total_documents",
        "total_properties",
        "total_candidates",
    )

    list_filter = (
        "status",
        "monitoring_date",
        "schedule",
    )

    search_fields = ("schedule__name",)


@admin.register(MonitoringRunDocument)
class MonitoringRunDocumentAdmin(MonitoringHistoryAdmin):

    list_display = (
        "id",
        "monitoring_run",
        "source",
        "publication_date",
        "status",
        "completed_pages",
        "failed_pages",
    )

    list_filter = (
        "status",
        "publication_date",
        "source",
    )


@admin.register(MonitoringResult)
class MonitoringResultAdmin(MonitoringHistoryAdmin):

    list_display = (
        "id",
        "monitoring_run",
        "property",
        "status",
        "coverage_status",
        "candidate_count",
    )

    list_filter = (
        "status",
        "coverage_status",
    )

    search_fields = (
        "property__property_code",
    )
