from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from companies.models import Company
from properties.models import Property, PropertyIdentifier
from notices.models import Notice, NoticeEntity
from matching.models import PropertyMatch

from monitoring.models import PropertyMatchReviewHistory
from monitoring.services.match_provenance import (
    is_match_provenance_current,
)


@transaction.atomic
def review_property_match(
    *,
    match_id,
    administrator,
    decision,
    remarks,
    expected_status,
):
    if not administrator.is_authenticated:
        raise PermissionDenied

    user = get_user_model().objects.filter(
        pk=administrator.pk,
        is_active=True,
        is_staff=True,
    ).first()

    from companies.internal_permissions import has_internal_permission

    if not user or not has_internal_permission(
        user,
        "monitoring.review_propertymatch",
    ):
        raise PermissionDenied

    if decision not in (
        "CONFIRMED",
        "REJECTED",
        "NEEDS_INFORMATION",
    ):
        raise ValidationError("Invalid review decision")

    if not isinstance(remarks, str) or not remarks.strip():
        raise ValidationError("Review remarks are required")

    if len(remarks.strip()) > 2000:
        raise ValidationError(
            "Review remarks cannot exceed 2000 characters"
        )

    identity = PropertyMatch.objects.get(pk=match_id)

    property = Property.objects.select_for_update().get(
        pk=identity.property_id
    )

    company = Company.objects.select_for_update().get(
        pk=property.company_id
    )

    notice = Notice.objects.select_for_update().get(
        pk=identity.notice_id
    )

    identifiers = list(
        PropertyIdentifier.objects.select_for_update()
        .filter(property=property)
        .order_by("pk")
    )

    list(
        NoticeEntity.objects.select_for_update()
        .filter(notice=notice)
        .order_by("pk")
    )

    match = PropertyMatch.objects.select_for_update().get(
        pk=match_id
    )

    if match.review_status != expected_status:
        raise ValidationError(
            "Match status changed. Reload before reviewing."
        )

    if match.review_status not in (
        "PENDING_REVIEW",
        "NEEDS_INFORMATION",
    ):
        raise ValidationError(
            "Match already has a final review decision"
        )

    if decision == "CONFIRMED":

        if match.match_level == PropertyMatch.MatchLevel.CONFLICT:
            raise ValidationError(
                "Conflicting property matches cannot be confirmed. "
                "Resolve the conflicting evidence first."
            )

        if notice.status != "APPROVED":
            raise ValidationError("Notice must be approved")

        if company.status != "ACTIVE":
            raise ValidationError("Company is inactive")

        if property.monitoring_status != "ACTIVE":
            raise ValidationError("Property is not active")

        if not identifiers:
            raise ValidationError("Property identifiers missing")

        if not is_match_provenance_current(match):
            raise ValidationError(
                "Match evidence is stale or unverified"
            )

        if not match.evidence.filter(
            comparison_status__in=["EXACT", "NORMALIZED"],
            property_identifier__property_id=property.pk,
            notice_entity__notice_id=notice.pk,
        ).exists():
            raise ValidationError("Linked identifier evidence missing")

    previous_status = match.review_status

    evidence_snapshot = {
        "match_id": match.pk,
        "property_id": match.property_id,
        "notice_id": match.notice_id,
        "match_level": match.match_level,
        "match_score": match.match_score,
        "algorithm_version": match.algorithm_version,
        "evidence": list(
            match.evidence.order_by("pk").values(
                "field_name",
                "registered_value",
                "extracted_value",
                "normalized_registered_value",
                "normalized_extracted_value",
                "comparison_status",
                "source_text",
                "explanation",
            )
        ),
    }

    match.review_status = decision

    match.save(
        update_fields=["review_status", "updated_at"]
    )

    history = PropertyMatchReviewHistory.objects.create(
        match=match,
        administrator=user,
        previous_status=previous_status,
        new_status=decision,
        remarks=remarks.strip(),
        evidence_snapshot=evidence_snapshot,
    )

    alert_id = None
    delivery_id = None

    if decision == "CONFIRMED":
        from monitoring.services.alerts import generate_company_alert

        alert_result = generate_company_alert(match.pk)
        alert_id = alert_result["alert_id"]

        from notifications.company_delivery import (
            queue_company_alert,
        )

        delivery_result = queue_company_alert(alert_id)
        delivery_id = delivery_result["delivery_id"]

        from notifications.company_recipient_resolution import (
            resolve_company_alert_recipients,
        )

        resolve_company_alert_recipients(alert_id)


    return {
        "alert_id": alert_id,
        "delivery_id": delivery_id,
        "match_id": match.pk,
        "review_status": match.review_status,
        "history_id": history.pk,
        "automatic_alert_allowed": False,
    }
