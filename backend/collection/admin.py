from django.contrib import admin

from .models import CollectionDispatch, CollectionRun, CollectionRunDocument, ScheduledCollectionSource


@admin.register(CollectionRun)
class CollectionRunAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "request_type",
        "status",
        "started_at",
        "execution_started_at",
        "heartbeat_enabled",
        "heartbeat_at",
        "worker_hostname",
        "finished_at",
        "total_documents",
        "successful_documents",
        "failed_documents",
    )

    list_filter = (
        "request_type",
        "status",
        "started_at",
    )

    search_fields = ("error_message",)

    readonly_fields = (
        "id",
        "request_type",
        "request_schema_version",
        "started_at",
        "execution_started_at",
        "heartbeat_enabled",
        "heartbeat_at",
        "worker_hostname",
        "celery_task_id",
        "ownership_revoked_at",
        "finished_at",
        "status",
        "total_documents",
        "successful_documents",
        "failed_documents",
        "error_message",
    )

    exclude = (
        "request_payload",
        "execution_token",
    )

    ordering = ("-started_at",)

    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CollectionRunDocument)
class CollectionRunDocumentAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "collection_run",
        "document",
        "added_at",
    )

    list_filter = ("added_at",)

    search_fields = ("document__title",)

    readonly_fields = (
        "id",
        "collection_run",
        "document",
        "added_at",
    )

    ordering = ("-added_at",)

    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CollectionDispatch)
class CollectionDispatchAdmin(admin.ModelAdmin):
    list_display = ("id", "collection_run", "status", "attempt_count", "max_attempts", "next_retry_at")
    list_filter = ("status",)
    search_fields = ("celery_task_id",)
    readonly_fields = [field.name for field in CollectionDispatch._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(ScheduledCollectionSource)
class ScheduledCollectionSourceAdmin(admin.ModelAdmin):
    list_display = ("source", "provider", "collection_time", "timezone", "is_enabled")
    list_filter = ("provider", "is_enabled", "timezone")
    search_fields = ("source__name",)
