from django.db import models


class PropertyMatch(models.Model):

    class MatchLevel(models.TextChoices):
        STRONG = "STRONG", "Strong Candidate"
        POTENTIAL = "POTENTIAL", "Potential Candidate"
        CONFLICT = "CONFLICT", "Conflicting Information"

    class ReviewStatus(models.TextChoices):
        PENDING_REVIEW = "PENDING_REVIEW", "Pending Review"
        CONFIRMED = "CONFIRMED", "Confirmed"
        REJECTED = "REJECTED", "Rejected"
        NEEDS_INFORMATION = "NEEDS_INFORMATION", "Needs Information"

    property = models.ForeignKey(
        "properties.Property",
        on_delete=models.PROTECT,
        related_name="notice_matches",
    )

    notice = models.ForeignKey(
        "notices.Notice",
        on_delete=models.PROTECT,
        related_name="property_matches",
    )

    match_level = models.CharField(
        max_length=20,
        choices=MatchLevel.choices,
        db_index=True,
    )

    review_status = models.CharField(
        max_length=30,
        choices=ReviewStatus.choices,
        default=ReviewStatus.PENDING_REVIEW,
        db_index=True,
    )

    match_score = models.PositiveSmallIntegerField(
        default=0,
    )

    matched_fields = models.JSONField(
        default=list,
        blank=True,
    )

    conflicting_fields = models.JSONField(
        default=list,
        blank=True,
    )

    missing_fields = models.JSONField(
        default=list,
        blank=True,
    )

    match_summary = models.TextField(blank=True)

    algorithm_version = models.CharField(
        max_length=30,
        default="1.0",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        db_table = "property_matches"

        ordering = ["-created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["property", "notice"],
                name="unique_property_notice_match",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    match_score__gte=0,
                    match_score__lte=100,
                ),
                name="property_match_score_range",
            ),
        ]

        indexes = [
            models.Index(
                fields=["property", "review_status"],
                name="match_property_review_idx",
            ),
            models.Index(
                fields=["review_status", "created_at"],
                name="match_review_created_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.property.property_code} | "
            f"Notice {self.notice_id} | "
            f"{self.match_level}"
        )


class PropertyMatchEvidence(models.Model):

    class ComparisonStatus(models.TextChoices):
        EXACT = "EXACT", "Exact Match"
        NORMALIZED = "NORMALIZED", "Normalized Match"
        ALIAS = "ALIAS", "Approved Alias"
        CONFLICT = "CONFLICT", "Conflict"
        MISSING = "MISSING", "Missing Information"
        PARTIAL = "PARTIAL", "Partial Match"

    match = models.ForeignKey(
        PropertyMatch,
        on_delete=models.CASCADE,
        related_name="evidence",
    )

    notice_entity = models.ForeignKey(
        "notices.NoticeEntity",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="matching_evidence",
    )

    property_identifier = models.ForeignKey(
        "properties.PropertyIdentifier",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="matching_evidence",
    )

    field_name = models.CharField(
        max_length=50,
        db_index=True,
    )

    registered_value = models.TextField(blank=True)

    extracted_value = models.TextField(blank=True)

    normalized_registered_value = models.TextField(
        blank=True,
    )

    normalized_extracted_value = models.TextField(
        blank=True,
    )

    comparison_status = models.CharField(
        max_length=20,
        choices=ComparisonStatus.choices,
    )

    source_text = models.TextField(blank=True)

    explanation = models.TextField(blank=True)

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        db_table = "property_match_evidence"

        ordering = ["id"]

        indexes = [
            models.Index(
                fields=["match", "field_name"],
                name="match_evidence_field_idx",
            ),
        ]

    def __str__(self):
        return (
            f"Match {self.match_id} | "
            f"{self.field_name} | "
            f"{self.comparison_status}"
        )

from .association_models import ScheduleAssociationReview  # noqa: E402,F401
