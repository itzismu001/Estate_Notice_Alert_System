from django.contrib import admin
from .models import SourceDocument, DocumentPage, ProcessingJob


@admin.register(SourceDocument)
class SourceDocumentAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "title",
        "source",
        "publication_date",
        "document_type",
        "status",
        "downloaded_at",
    )

    list_filter = (
        "status",
        "document_type",
        "publication_date",
        "source",
    )

    search_fields = (
        "title",
        "source__name",
        "file_hash",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    ordering = ("-created_at",)


@admin.register(DocumentPage)
class DocumentPageAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "document",
        "page_number",
        "page_type",
        "processing_status",
    )

    list_filter = (
        "page_type",
        "processing_status",
    )

    search_fields = (
        "document__title",
        "extracted_text",
        "ocr_text",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    ordering = ("document", "page_number")


@admin.register(ProcessingJob)
class ProcessingJobAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "document",
        "page",
        "job_type",
        "status",
        "retry_count",
        "max_retries",
        "created_at",
    )

    list_filter = (
        "job_type",
        "status",
    )

    search_fields = (
        "document__title",
        "celery_task_id",
        "error_message",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    ordering = ("-created_at",)


from .models import ProcessingDispatch


@admin.register(ProcessingDispatch)
class ProcessingDispatchAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "document",
        "status",
        "attempt_count",
        "max_attempts",
        "next_retry_at",
        "submitted_at",
        "created_at",
    )

    list_filter = (
        "status",
        "created_at",
    )

    search_fields = (
        "document__title",
        "celery_task_id",
        "error_message",
    )

    readonly_fields = (
        "document",
        "status",
        "celery_task_id",
        "attempt_count",
        "max_attempts",
        "next_retry_at",
        "last_attempt_at",
        "submitted_at",
        "consumed_at",
        "error_message",
        "created_at",
        "updated_at",
    )

    ordering = ("-created_at",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
