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


from .models import (
    NoticeAssociationReview,
    NoticeScheduleAssignment,
    NoticeAssociationHistory,
)


@admin.register(NoticeAssociationReview)
class NoticeAssociationReviewAdmin(MonitoringHistoryAdmin):

    list_display = (
        "id",
        "notice",
        "version",
        "status",
        "reviewed_by",
        "reviewed_at",
    )

    list_filter = ("status", "reviewed_at")

    search_fields = (
        "notice__title",
        "remarks",
    )

    actions = None


@admin.register(NoticeScheduleAssignment)
class NoticeScheduleAssignmentAdmin(MonitoringHistoryAdmin):

    list_display = (
        "id",
        "review",
        "schedule_key",
        "entity_id_snapshot",
        "entity_type_snapshot",
    )

    list_filter = (
        "schedule_key",
        "entity_type_snapshot",
    )

    search_fields = (
        "entity_value_snapshot",
        "source_text_snapshot",
    )

    actions = None


@admin.register(NoticeAssociationHistory)
class NoticeAssociationHistoryAdmin(MonitoringHistoryAdmin):

    list_display = (
        "id",
        "review",
        "action",
        "administrator",
        "created_at",
    )

    list_filter = ("action", "created_at")

    actions = None


from monitoring.models import PropertyMatchReviewHistory


@admin.register(PropertyMatchReviewHistory)
class PropertyMatchReviewHistoryAdmin(MonitoringHistoryAdmin):

    list_display = (
        "id",
        "match",
        "administrator",
        "previous_status",
        "new_status",
        "created_at",
    )

    list_filter = (
        "new_status",
        "created_at",
    )

    readonly_fields = (
        "match",
        "administrator",
        "previous_status",
        "new_status",
        "remarks",
        "evidence_snapshot",
        "created_at",
    )

    actions = None


from monitoring.models import (
    CompanyAlert,
    AlertReadStatus,
    AlertHistory,
)


@admin.register(CompanyAlert)
class CompanyAlertAdmin(MonitoringHistoryAdmin):

    list_display = (
        "id",
        "company",
        "match",
        "status",
        "created_at",
    )

    list_filter = ("status", "created_at")

    actions = None


@admin.register(AlertReadStatus)
class AlertReadStatusAdmin(MonitoringHistoryAdmin):

    list_display = ("id", "alert", "user", "read_at")

    actions = None


@admin.register(AlertHistory)
class AlertHistoryAdmin(MonitoringHistoryAdmin):

    list_display = (
        "id",
        "alert",
        "action",
        "created_at",
    )

    actions = None


from monitoring.models import MonitoringReevaluation


@admin.register(MonitoringReevaluation)
class MonitoringReevaluationAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "monitoring_result",
        "notice",
        "association_review",
        "status",
        "attempt_count",
        "created_at",
        "completed_at",
    )

    list_filter = ("status", "created_at")

    search_fields = (
        "monitoring_result__property__property_code",
        "notice__title",
        "error_message",
    )

    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
