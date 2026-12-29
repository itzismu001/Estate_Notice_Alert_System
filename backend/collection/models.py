from django.db import models
from django.core.exceptions import ValidationError
from datetime import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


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

    scheduled_source = models.ForeignKey(
        "ScheduledCollectionSource",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="collection_runs",
    )

    scheduled_local_date = models.DateField(null=True, blank=True)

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
            models.UniqueConstraint(
                fields=["scheduled_source", "scheduled_local_date"],
                condition=models.Q(scheduled_source__isnull=False, scheduled_local_date__isnull=False),
                name="unique_scheduled_source_local_date",
            ),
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


class CollectionExecutionAttempt(models.Model):

    class Status(models.TextChoices):
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        PARTIAL = "PARTIAL", "Partially Completed"
        ABANDONED = "ABANDONED", "Abandoned"

    collection_run = models.ForeignKey(
        CollectionRun,
        on_delete=models.CASCADE,
        related_name="execution_attempts",
    )

    retry_count = models.PositiveIntegerField(
        default=0,
    )

    max_retries = models.PositiveIntegerField(
        default=3,
    )

    execution_token = models.UUIDField(
        unique=True,
        editable=False,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.RUNNING,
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

    heartbeat_enabled = models.BooleanField(
        default=False,
    )

    heartbeat_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    started_at = models.DateTimeField()

    finished_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    ownership_revoked_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    error_message = models.TextField(
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:

        db_table = "collection_execution_attempts"

        ordering = [
            "collection_run_id",
            "retry_count",
        ]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "collection_run",
                    "retry_count",
                ],
                name="unique_collection_retry_number",
            ),
            models.UniqueConstraint(
                fields=["collection_run"],
                condition=models.Q(
                    status="RUNNING",
                ),
                name="unique_running_collection_attempt",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    retry_count__lte=models.F(
                        "max_retries"
                    )
                ),
                name="collection_retry_within_limit",
            ),
        ]

        indexes = [
            models.Index(
                fields=[
                    "status",
                    "heartbeat_at",
                ],
                name="coll_attempt_heartbeat_idx",
            ),
        ]

    def __str__(self):

        return (
            f"Collection {self.collection_run_id} - "
            f"Attempt {self.retry_count + 1} - "
            f"{self.status}"
        )


class ScheduledCollectionSource(models.Model):
    class Provider(models.TextChoices):
        INDUPAPER = "INDUPAPER", "Indupaper"
        AUTHORIZED_PDF = "AUTHORIZED_PDF", "Authorized publisher PDF"

    source = models.OneToOneField(
        "sources.Source", on_delete=models.PROTECT, related_name="collection_schedule"
    )
    provider = models.CharField(max_length=30, choices=Provider.choices, default=Provider.INDUPAPER)
    collection_time = models.TimeField(default=time(6, 0))
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    is_enabled = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "scheduled_collection_sources"
        ordering = ["source__name"]

    def clean(self):
        if self.source_id:
            if self.source.source_type != "NEWSPAPER":
                raise ValidationError({"source": "Scheduled collection requires a newspaper source."})
            from collection.services.newspaper_providers import (
                ProviderConfigurationError,
                resolve_newspaper_provider,
            )
            try:
                definition = resolve_newspaper_provider(self.source.name)
            except ProviderConfigurationError as error:
                raise ValidationError({"provider": str(error)}) from error
            if self.provider != definition.provider:
                raise ValidationError({"provider": "Provider does not match the configured newspaper edition."})
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, TypeError):
            raise ValidationError({"timezone": "Enter a valid IANA timezone."})

    def __str__(self):
        return f"{self.source.name} at {self.collection_time} ({self.timezone})"



class CollectionDispatch(models.Model):

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SUBMITTING = "SUBMITTING", "Submitting"
        SUBMITTED = "SUBMITTED", "Submitted"
        RETRY_WAIT = "RETRY_WAIT", "Waiting for Retry"
        CONSUMED = "CONSUMED", "Consumed"
        EXHAUSTED = "EXHAUSTED", "Exhausted"
        CANCELLED = "CANCELLED", "Cancelled"

    collection_run = models.ForeignKey(
        CollectionRun,
        on_delete=models.CASCADE,
        related_name="dispatches",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    celery_task_id = models.CharField(
        max_length=255,
        unique=True,
    )

    execution_retry_count = models.PositiveIntegerField(
        default=0,
    )

    attempt_count = models.PositiveIntegerField(
        default=0,
    )

    max_attempts = models.PositiveIntegerField(
        default=5,
    )

    next_retry_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
    )

    last_attempt_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    submitted_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    consumed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    error_message = models.TextField(
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        db_table = "collection_dispatches"

        ordering = ["-created_at", "-id"]

        constraints = [
            models.UniqueConstraint(
                fields=["collection_run"],
                condition=models.Q(
                    status__in=[
                        "PENDING",
                        "SUBMITTING",
                        "SUBMITTED",
                        "RETRY_WAIT",
                    ]
                ),
                name="unique_active_collection_dispatch",
            ),
            models.CheckConstraint(
                condition=models.Q(max_attempts__gte=1),
                name="coll_dispatch_max_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    attempt_count__lte=models.F("max_attempts")
                ),
                name="coll_dispatch_attempt_limit",
            ),
        ]

        indexes = [
            models.Index(
                fields=["status", "next_retry_at"],
                name="coll_dispatch_retry_idx",
            ),
        ]

    def __str__(self):
        return (
            f"Dispatch {self.id} - "
            f"Collection {self.collection_run_id} - "
            f"{self.status}"
        )
