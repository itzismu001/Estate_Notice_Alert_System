from django.db import models


class CollectionRun(models.Model):

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        PARTIAL = "PARTIAL", "Partially Completed"

    class RequestType(models.TextChoices):
        LEGACY = "LEGACY", "Legacy"
        MANUAL = "MANUAL", "Manual"
        SCHEDULED = "SCHEDULED", "Scheduled"

    request_type = models.CharField(
        max_length=20,
        choices=RequestType.choices,
        default=RequestType.LEGACY,
    )

    request_payload = models.JSONField(
        null=True,
        blank=True,
    )

    request_schema_version = (
        models.PositiveSmallIntegerField(
            default=0,
        )
    )

    execution_started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    execution_token = models.UUIDField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
    )

    heartbeat_enabled = models.BooleanField(
        default=False,
    )

    heartbeat_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
    )

    worker_hostname = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    celery_task_id = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    ownership_revoked_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    started_at = models.DateTimeField(
        auto_now_add=True,
    )

    finished_at = models.DateTimeField(
        blank=True,
        null=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    total_documents = models.PositiveIntegerField(
        default=0,
    )

    successful_documents = models.PositiveIntegerField(
        default=0,
    )

    failed_documents = models.PositiveIntegerField(
        default=0,
    )

    error_message = models.TextField(
        blank=True,
    )

    class Meta:

        db_table = "collection_runs"

        ordering = ["-started_at"]

        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        request_type="LEGACY",
                        request_payload__isnull=True,
                        request_schema_version=0,
                    )
                    |
                    models.Q(
                        request_type__in=[
                            "MANUAL",
                            "SCHEDULED",
                        ],
                        request_payload__isnull=False,
                        request_schema_version__gte=1,
                    )
                ),
                name="valid_collection_request_metadata",
            ),
        ]

    def __str__(self):

        return (
            f"Collection Run {self.id} - "
            f"{self.status}"
        )


class CollectionRunDocument(models.Model):

    collection_run = models.ForeignKey(
        CollectionRun,
        on_delete=models.CASCADE,
        related_name="run_documents",
    )

    document = models.ForeignKey(
        "documents.SourceDocument",
        on_delete=models.PROTECT,
        related_name="collection_records",
    )

    added_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:

        db_table = "collection_run_documents"

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "collection_run",
                    "document",
                ],
                name="unique_collection_run_document",
            ),
        ]

    def __str__(self):

        return (
            f"Run {self.collection_run_id} - "
            f"Document {self.document_id}"
        )
