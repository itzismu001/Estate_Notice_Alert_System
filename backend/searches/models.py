
from django.db import models
from django.conf import settings
from django.contrib.auth.models import User


class SavedSearch(models.Model):

    class MatchMode(models.TextChoices):
        ALL = "ALL", "Match All Criteria"
        ANY = "ANY", "Match Any Criteria"

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="saved_searches"
    )

    name = models.CharField(max_length=255)

    match_mode = models.CharField(
        max_length=10,
        choices=MatchMode.choices,
        default=MatchMode.ALL
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "saved_searches"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} - User {self.user_id}"


class SavedSearchCriteria(models.Model):

    class FieldType(models.TextChoices):
        PROPERTY_NUMBER = "PROPERTY_NUMBER", "Property Number"
        SURVEY_NUMBER = "SURVEY_NUMBER", "Survey Number"
        SUBDIVISION_NUMBER = "SUBDIVISION_NUMBER", "Subdivision Number"
        TP_NUMBER = "TP_NUMBER", "TP Number"
        PLOT_NUMBER = "PLOT_NUMBER", "Plot Number"
        PROPERTY_ADDRESS = "PROPERTY_ADDRESS", "Property Address"
        LOCATION = "LOCATION", "Location"
        OWNER = "OWNER", "Owner"
        LEGAL_HEIR = "LEGAL_HEIR", "Legal Heir"
        ADVOCATE = "ADVOCATE", "Advocate"

    class MatchType(models.TextChoices):
        EXACT = "EXACT", "Exact Match"
        CONTAINS = "CONTAINS", "Contains"
        PARTIAL = "PARTIAL", "Partial Match"

    saved_search = models.ForeignKey(
        SavedSearch,
        on_delete=models.CASCADE,
        related_name="criteria"
    )

    field_type = models.CharField(
        max_length=30,
        choices=FieldType.choices
    )

    match_type = models.CharField(
        max_length=15,
        choices=MatchType.choices,
        default=MatchType.CONTAINS
    )

    search_value = models.CharField(max_length=500)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "saved_search_criteria"
        ordering = ["id"]

    def __str__(self):
        return f"{self.field_type}: {self.search_value}"


class SavedSearchMatch(models.Model):
    class VerificationStatus(models.TextChoices):
        PENDING = "PENDING", "Pending verification"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"
        REVOKED = "REVOKED", "Revoked"
        INVALIDATED = "INVALIDATED", "Invalidated"

    saved_search = models.ForeignKey(SavedSearch, on_delete=models.CASCADE, related_name="matches")
    notice = models.ForeignKey("notices.Notice", on_delete=models.CASCADE, related_name="saved_search_matches")
    matched_criteria = models.JSONField(default=list, blank=True)
    matched_at = models.DateTimeField(auto_now_add=True)
    is_current = models.BooleanField(default=True, db_index=True)
    verification_status = models.CharField(
        max_length=12,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING,
        db_index=True,
    )
    verification_decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="property_match_verification_decisions",
    )
    verification_decided_at = models.DateTimeField(blank=True, null=True)
    verification_remarks = models.TextField(blank=True)
    verification_evidence = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "saved_search_matches"
        ordering = ["-matched_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["saved_search", "notice"], name="unique_saved_search_notice_match")]
        indexes = [models.Index(fields=["notice", "matched_at"], name="saved_match_notice_idx")]


class PropertyMatchVerificationHistory(models.Model):
    class Action(models.TextChoices):
        PENDING = "PENDING", "Pending verification"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"
        REVOKED = "REVOKED", "Revoked"
        INVALIDATED = "INVALIDATED", "Invalidated by changed evidence"

    match = models.ForeignKey(
        SavedSearchMatch,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="verification_history",
    )
    match_id_snapshot = models.PositiveBigIntegerField()
    saved_search_id_snapshot = models.PositiveBigIntegerField()
    notice_id_snapshot = models.PositiveBigIntegerField()
    action = models.CharField(max_length=12, choices=Action.choices)
    administrator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="property_match_verification_history",
    )
    remarks = models.TextField(blank=True)
    evidence = models.JSONField(default=list, blank=True)
    previous_evidence = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "property_match_verification_history"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["notice_id_snapshot", "created_at"], name="pmvh_notice_created_idx"),
            models.Index(fields=["saved_search_id_snapshot", "created_at"], name="pmvh_search_created_idx"),
        ]

