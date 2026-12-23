from datetime import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class MonitoringSchedule(models.Model):

    name = models.CharField(
        max_length=150,
        unique=True,
    )

    monitoring_time = models.TimeField(
        default=time(8, 0),
    )

    timezone = models.CharField(
        max_length=64,
        default="Asia/Kolkata",
    )

    sources = models.ManyToManyField(
        "sources.Source",
        related_name="monitoring_schedules",
        blank=True,
    )

    is_enabled = models.BooleanField(
        default=False,
        db_index=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def clean(self):
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, TypeError):
            raise ValidationError({
                "timezone": "Enter a valid IANA timezone."
            })

    class Meta:
        db_table = "monitoring_schedules"
        ordering = ["name"]

    def __str__(self):
        return self.name


class MonitoringRun(models.Model):

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        PARTIAL = "PARTIAL", "Partially Completed"
        FAILED = "FAILED", "Failed"

    schedule = models.ForeignKey(
        MonitoringSchedule,
        on_delete=models.PROTECT,
        related_name="runs",
    )

    monitoring_date = models.DateField(
        db_index=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    expected_sources = models.PositiveIntegerField(
        default=0,
    )

    sources_initialized = models.BooleanField(
        default=False,
    )

    properties_initialized = models.BooleanField(
        default=False,
    )

    total_documents = models.PositiveIntegerField(
        default=0,
    )

    completed_documents = models.PositiveIntegerField(
        default=0,
    )

    failed_documents = models.PositiveIntegerField(
        default=0,
    )

    total_properties = models.PositiveIntegerField(
        default=0,
    )

    processed_properties = models.PositiveIntegerField(
        default=0,
    )

    total_candidates = models.PositiveIntegerField(
        default=0,
    )

    started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    completed_at = models.DateTimeField(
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
        db_table = "monitoring_runs"
        ordering = ["-monitoring_date", "-id"]

        constraints = [
            models.UniqueConstraint(
                fields=["schedule", "monitoring_date"],
                name="unique_daily_monitoring_run",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    processed_properties__lte=models.F(
                        "total_properties"
                    )
                ),
                name="monitor_processed_property_limit",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    total_documents__gte=(
                        models.F("completed_documents")
                        + models.F("failed_documents")
                    )
                ),
                name="monitor_document_count_limit",
            ),
        ]

    def __str__(self):
        return (
            f"{self.schedule.name} | "
            f"{self.monitoring_date} | "
            f"{self.status}"
        )


class MonitoringRunDocument(models.Model):

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"
        DOWNLOADED = "DOWNLOADED", "Downloaded"
        PROCESSING = "PROCESSING", "Processing"
        COMPLETED = "COMPLETED", "Completed"
        PARTIAL = "PARTIAL", "Partial Coverage"
        FAILED = "FAILED", "Failed"

    monitoring_run = models.ForeignKey(
        MonitoringRun,
        on_delete=models.CASCADE,
        related_name="documents",
    )

    source = models.ForeignKey(
        "sources.Source",
        on_delete=models.PROTECT,
        related_name="monitoring_records",
    )

    document = models.ForeignKey(
        "documents.SourceDocument",
        on_delete=models.PROTECT,
        related_name="monitoring_records",
        null=True,
        blank=True,
    )

    publication_date = models.DateField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    total_pages = models.PositiveIntegerField(
        default=0,
    )

    completed_pages = models.PositiveIntegerField(
        default=0,
    )

    failed_pages = models.PositiveIntegerField(
        default=0,
    )

    detected_notices = models.PositiveIntegerField(
        default=0,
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
        db_table = "monitoring_run_documents"

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "monitoring_run",
                    "source",
                    "publication_date",
                ],
                condition=models.Q(document__isnull=True),
                name="unique_expected_monitor_source",
            ),
            models.UniqueConstraint(
                fields=["monitoring_run", "document"],
                condition=models.Q(document__isnull=False),
                name="unique_monitor_run_document",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    total_pages__gte=(
                        models.F("completed_pages")
                        + models.F("failed_pages")
                    )
                ),
                name="monitor_page_count_limit",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status__in=[
                            "PENDING",
                            "UNAVAILABLE",
                            "FAILED",
                        ]
                    )
                    | models.Q(document__isnull=False)
                ),
                name="monitor_status_requires_document",
            ),
        ]

    def __str__(self):
        return (
            f"{self.source_id} | "
            f"{self.publication_date} | "
            f"{self.status}"
        )


class MonitoringResult(models.Model):

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        MATCHING_PENDING = (
            "MATCHING_PENDING",
            "Matching Pending",
        )
        CANDIDATES_FOUND = (
            "CANDIDATES_FOUND",
            "Candidates Found",
        )
        NO_CANDIDATES = (
            "NO_CANDIDATES",
            "No Candidates Found",
        )
        INCOMPLETE = "INCOMPLETE", "Incomplete Coverage"
        FAILED = "FAILED", "Failed"
        SKIPPED = "SKIPPED", "Skipped"

    class Coverage(models.TextChoices):
        UNKNOWN = "UNKNOWN", "Unknown"
        COMPLETE = "COMPLETE", "Complete"
        PARTIAL = "PARTIAL", "Partial"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"

    monitoring_run = models.ForeignKey(
        MonitoringRun,
        on_delete=models.CASCADE,
        related_name="results",
    )

    property = models.ForeignKey(
        "properties.Property",
        on_delete=models.PROTECT,
        related_name="monitoring_results",
    )

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    coverage_status = models.CharField(
        max_length=20,
        choices=Coverage.choices,
        default=Coverage.UNKNOWN,
    )

    notices_checked = models.PositiveIntegerField(
        default=0,
    )

    candidate_count = models.PositiveIntegerField(
        default=0,
    )

    matches = models.ManyToManyField(
        "matching.PropertyMatch",
        related_name="monitoring_results",
        blank=True,
    )

    matching_version = models.CharField(
        max_length=50,
        blank=True,
    )

    result_summary = models.TextField(
        blank=True,
    )

    error_message = models.TextField(
        blank=True,
    )

    processed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        db_table = "monitoring_results"

        constraints = [
            models.UniqueConstraint(
                fields=["monitoring_run", "property"],
                name="unique_monitor_run_property",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(status="NO_CANDIDATES")
                    | models.Q(
                        coverage_status="COMPLETE",
                        candidate_count=0,
                        processed_at__isnull=False,
                    )
                ),
                name="monitor_no_candidate_validity",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(status="CANDIDATES_FOUND")
                    | models.Q(candidate_count__gt=0)
                ),
                name="monitor_candidate_count_validity",
            ),
        ]

        indexes = [
            models.Index(
                fields=["property", "status"],
                name="monitor_property_status_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.property_id} | "
            f"{self.monitoring_run_id} | "
            f"{self.status}"
        )
