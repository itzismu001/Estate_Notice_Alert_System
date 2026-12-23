"""Property monitoring lifecycle services."""

from django.core.exceptions import ValidationError
from django.db import transaction

from companies.models import Company
from properties.models import Property


@transaction.atomic
def activate_property_monitoring(property_id):

    record = Property.objects.select_for_update().get(
        pk=property_id
    )

    company = Company.objects.select_for_update().get(
        pk=record.company_id
    )

    if company.status != Company.Status.ACTIVE:
        raise ValidationError(
            "Cannot activate monitoring for an inactive company."
        )

    if record.monitoring_status == Property.MonitoringStatus.ARCHIVED:
        raise ValidationError(
            "Archived properties cannot be activated directly."
        )

    if not record.identifiers.exists():
        raise ValidationError(
            "At least one property identifier is required."
        )

    if not (record.village.strip() or record.locality.strip()):
        raise ValidationError(
            "A village or locality is required."
        )

    record.monitoring_status = Property.MonitoringStatus.ACTIVE
    record.save()

    return record


@transaction.atomic
def pause_property_monitoring(property_id):

    record = Property.objects.select_for_update().get(
        pk=property_id
    )

    if record.monitoring_status != Property.MonitoringStatus.ACTIVE:
        raise ValidationError(
            "Only active properties can be paused."
        )

    record.monitoring_status = Property.MonitoringStatus.PAUSED
    record.save()

    return record
