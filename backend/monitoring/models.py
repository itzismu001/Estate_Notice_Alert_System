from django.conf import settings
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


class NoticeAssociationReview(models.Model):

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        INVALIDATED = "INVALIDATED", "Invalidated"
        SUPERSEDED = "SUPERSEDED", "Superseded"

    notice = models.ForeignKey(
        "notices.Notice",
        on_delete=models.PROTECT,
        related_name="association_reviews",
    )

    version = models.PositiveIntegerField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    evidence_fingerprint = models.CharField(
        max_length=64,
        blank=True,
    )

    evidence_snapshot = models.JSONField(
        default=dict,
        blank=True,
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notice_association_reviews",
    )

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    remarks = models.TextField(blank=True)

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        db_table = "monitor_notice_association_reviews"

        ordering = ["-version"]

        permissions = [
            (
                "verify_notice_associations",
                "Can verify notice property schedule associations",
            ),
        ]

        constraints = [
            models.UniqueConstraint(
                fields=["notice", "version"],
                name="unique_notice_assoc_version",
            ),
            models.UniqueConstraint(
                fields=["notice"],
                condition=models.Q(status="APPROVED"),
                name="unique_approved_notice_assoc",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="notice_assoc_positive_version",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(status="APPROVED")
                    | (
                        models.Q(reviewed_at__isnull=False)
                        & ~models.Q(evidence_fingerprint="")
                    )
                ),
                name="approved_notice_assoc_valid",
            ),
        ]

    def __str__(self):
        return (
            f"Notice {self.notice_id} | "
            f"Version {self.version} | "
            f"{self.status}"
        )


class NoticeScheduleAssignment(models.Model):

    review = models.ForeignKey(
        NoticeAssociationReview,
        on_delete=models.PROTECT,
        related_name="assignments",
    )

    entity = models.ForeignKey(
        "notices.NoticeEntity",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="schedule_assignments",
    )

    entity_id_snapshot = models.PositiveBigIntegerField()

    schedule_key = models.CharField(
        max_length=100,
    )

    entity_type_snapshot = models.CharField(
        max_length=30,
    )

    entity_value_snapshot = models.TextField()

    confidence_snapshot = models.CharField(
        max_length=10,
    )

    source_text_snapshot = models.TextField(
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    def clean(self):
        super().clean()

        if not self.schedule_key.strip():
            raise ValidationError({
                "schedule_key": "Schedule key is required."
            })

        if self.entity_id and self.review_id:
            if self.entity.notice_id != self.review.notice_id:
                raise ValidationError({
                    "entity": "Entity belongs to another notice."
                })

            if self.entity_id != self.entity_id_snapshot:
                raise ValidationError({
                    "entity": "Entity snapshot ID does not match."
                })

    class Meta:
        db_table = "monitor_notice_schedule_assignments"

        ordering = ["schedule_key", "entity_id_snapshot"]

        constraints = [
            models.UniqueConstraint(
                fields=["review", "entity_id_snapshot"],
                name="unique_review_entity_assignment",
            ),
            models.CheckConstraint(
                condition=~models.Q(schedule_key=""),
                name="notice_assignment_nonempty_key",
            ),
        ]

    def __str__(self):
        return (
            f"Review {self.review_id} | "
            f"Schedule {self.schedule_key} | "
            f"Entity {self.entity_id_snapshot}"
        )


class NoticeAssociationHistory(models.Model):

    class Action(models.TextChoices):
        CREATED = "CREATED", "Created"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        INVALIDATED = "INVALIDATED", "Invalidated"
        SUPERSEDED = "SUPERSEDED", "Superseded"

    review = models.ForeignKey(
        NoticeAssociationReview,
        on_delete=models.PROTECT,
        related_name="history",
    )

    action = models.CharField(
        max_length=20,
        choices=Action.choices,
    )

    administrator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notice_association_actions",
    )

    previous_status = models.CharField(
        max_length=20,
        blank=True,
    )

    new_status = models.CharField(
        max_length=20,
    )

    remarks = models.TextField(blank=True)

    snapshot = models.JSONField(
        default=dict,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        db_table = "monitor_notice_association_history"

        ordering = ["-created_at", "-id"]

    def __str__(self):
        return (
            f"Review {self.review_id} | "
            f"{self.action}"
        )


class MonitoringMatchProvenance(models.Model):
    match = models.OneToOneField(
        "matching.PropertyMatch",
        on_delete=models.PROTECT,
        related_name="monitoring_provenance",
    )

    association_review = models.ForeignKey(
        "matching.ScheduleAssociationReview",
        on_delete=models.PROTECT,
        related_name="monitoring_matches",
    )

    evidence_digest = models.CharField(max_length=64)

    assignments_snapshot = models.JSONField(default=list)

    property_snapshot = models.JSONField(default=dict)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "monitoring_match_provenance"


class PropertyMatchReviewHistory(models.Model):

    match = models.ForeignKey(
        "matching.PropertyMatch",
        on_delete=models.PROTECT,
        related_name="verification_history",
    )

    administrator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="property_match_reviews",
    )

    previous_status = models.CharField(max_length=30)

    new_status = models.CharField(max_length=30)

    remarks = models.TextField()

    evidence_snapshot = models.JSONField(default=dict)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "monitoring_property_match_review_history"

        ordering = ["-created_at"]

        permissions = [
            (
                "review_propertymatch",
                "Can verify property notice matches",
            ),
        ]


class CompanyAlert(models.Model):

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.PROTECT,
        related_name="monitoring_alerts",
    )

    match = models.OneToOneField(
        "matching.PropertyMatch",
        on_delete=models.PROTECT,
        related_name="company_alert",
    )

    review = models.ForeignKey(
        PropertyMatchReviewHistory,
        on_delete=models.PROTECT,
    )

    title = models.CharField(max_length=255)

    message = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "monitoring_company_alerts"
        ordering = ["-created_at"]


class AlertReadStatus(models.Model):

    alert = models.ForeignKey(
        CompanyAlert,
        on_delete=models.CASCADE,
        related_name="read_receipts",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )

    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "monitoring_alert_read_status"

        constraints = [
            models.UniqueConstraint(
                fields=["alert", "user"],
                name="unique_monitoring_alert_reader",
            )
        ]


class AlertHistory(models.Model):

    alert = models.ForeignKey(
        CompanyAlert,
        on_delete=models.PROTECT,
        related_name="history",
    )

    action = models.CharField(max_length=30)

    remarks = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "monitoring_alert_history"
        ordering = ["-created_at"]


class MonitoringReevaluation(models.Model):

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        BLOCKED = "BLOCKED", "Blocked"
        FAILED = "FAILED", "Failed"

    monitoring_result = models.ForeignKey(
        MonitoringResult,
        on_delete=models.PROTECT,
        related_name="reevaluations",
    )

    notice = models.ForeignKey(
        "notices.Notice",
        on_delete=models.PROTECT,
        related_name="monitoring_reevaluations",
    )

    association_review = models.ForeignKey(
        "matching.ScheduleAssociationReview",
        on_delete=models.PROTECT,
        related_name="monitoring_reevaluations",
    )

    match = models.ForeignKey(
        "matching.PropertyMatch",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reevaluations",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    outcome = models.JSONField(default=dict, blank=True)

    attempt_count = models.PositiveIntegerField(default=0)

    error_message = models.TextField(blank=True)

    started_at = models.DateTimeField(null=True, blank=True)

    completed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "monitoring_reevaluations"

        ordering = ["created_at", "pk"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "monitoring_result",
                    "notice",
                    "association_review",
                ],
                name="unique_monitor_reevaluation",
            ),
        ]

        indexes = [
            models.Index(
                fields=["status", "created_at"],
                name="monitor_reeval_status_idx",
            ),
        ]

    def __str__(self):
        return (
            f"Result {self.monitoring_result_id} | "
            f"Notice {self.notice_id} | "
            f"{self.status}"
        )


class AlertValidationState(models.Model):
    key = models.CharField(
        max_length=50,
        unique=True,
        default="company-alerts",
    )
    cursor = models.PositiveBigIntegerField(default=0)
    completed_cycles = models.PositiveBigIntegerField(default=0)
    last_report = models.JSONField(default=dict, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.key
