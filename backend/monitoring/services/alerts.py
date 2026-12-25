from django.db import transaction
from django.core.exceptions import ValidationError

from companies.models import Company
from properties.models import Property, PropertyIdentifier
from notices.models import Notice, NoticeEntity
from matching.models import PropertyMatch

from monitoring.models import (
    CompanyAlert,
    AlertHistory,
    PropertyMatchReviewHistory,
)

from monitoring.services.match_provenance import (
    is_match_provenance_current,
)

from monitoring.services.alert_messages import (
    build_alert_message,
)


@transaction.atomic
def generate_company_alert(match_id):

    identity = PropertyMatch.objects.get(pk=match_id)

    prop = Property.objects.select_for_update().get(
        pk=identity.property_id
    )

    company = Company.objects.select_for_update().get(
        pk=prop.company_id
    )

    notice = Notice.objects.select_for_update().get(
        pk=identity.notice_id
    )

    list(
        PropertyIdentifier.objects.select_for_update()
        .filter(property=prop).order_by("pk")
    )

    list(
        NoticeEntity.objects.select_for_update()
        .filter(notice=notice).order_by("pk")
    )

    match = PropertyMatch.objects.select_for_update().get(
        pk=match_id
    )

    if match.review_status != "CONFIRMED":
        raise ValidationError("Match is not confirmed")

    if match.match_level == "CONFLICT":
        raise ValidationError(
            "Conflicting property matches cannot generate alerts"
        )

    if notice.status != "APPROVED":
        raise ValidationError("Notice is not approved")

    if company.status != "ACTIVE":
        raise ValidationError("Company is inactive")

    if prop.monitoring_status != "ACTIVE":
        raise ValidationError("Property is not active")

    if not is_match_provenance_current(match):
        raise ValidationError("Match provenance is stale")

    review = PropertyMatchReviewHistory.objects.filter(
        match=match
    ).order_by("-pk").first()

    if not review or review.new_status != "CONFIRMED":
        raise ValidationError("Confirmation history missing")

    snapshot = {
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

    if snapshot != review.evidence_snapshot:
        raise ValidationError("Reviewed evidence has changed")

    if not match.evidence.filter(
        comparison_status__in=["EXACT", "NORMALIZED"],
        property_identifier__property_id=prop.pk,
        notice_entity__notice_id=notice.pk,
    ).exists():
        raise ValidationError("Linked identifier evidence missing")

    alert, created = CompanyAlert.objects.get_or_create(
        match=match,
        defaults={
            "company": company,
            "review": review,
            **build_alert_message(
                company=company,
                property=prop,
                notice=notice,
                match=match,
            ),
        },
    )

    if (
        alert.company_id != company.pk
        or alert.review_id != review.pk
        or alert.status != "ACTIVE"
    ):
        raise ValidationError("Existing alert requires review")

    if created:
        AlertHistory.objects.create(
            alert=alert,
            action="CREATED",
            remarks="Generated from confirmed match",
        )

    return {
        "alert_id": alert.pk,
        "created": created,
        "company_id": company.pk,
        "external_delivery": False,
    }
