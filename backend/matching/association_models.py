from django.conf import settings
from django.db import models


class ScheduleAssociationReview(models.Model):
    """Each decision appends a revision. Only the latest revision can be current."""

    notice = models.ForeignKey("notices.Notice", on_delete=models.PROTECT,
                               related_name="schedule_association_reviews")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                 related_name="+")
    decision = models.CharField(max_length=10, choices=[
        ("VERIFIED", "Verified"), ("REVOKED", "Revoked")])
    evidence_digest = models.CharField(max_length=64)
    assignments = models.JSONField(default=list, blank=True)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [("verify_schedule_associations", "Verify notice schedule assignments")]
        indexes = [models.Index(fields=["notice", "-id"], name="schedule_review_latest")]
