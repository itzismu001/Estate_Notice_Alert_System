"""Company contact consent and recipient eligibility services."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from companies.models import (
    Company,
    CompanyContact,
    CompanyContactConsent,
    CompanyContactConsentHistory,
)


Consent = CompanyContactConsent
History = CompanyContactConsentHistory


class ConsentConflict(Exception):
    pass


def require_permission(actor, permission):

    if not (
        actor
        and actor.is_authenticated
        and actor.is_active
        and actor.is_staff
        and actor.has_perm(permission)
    ):
        raise PermissionError(
            "Insufficient permission to manage company contacts."
        )


def required_text(value, field, max_length):

    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value.strip()) > max_length
    ):
        raise ValidationError({
            field: f"Required, maximum {max_length} characters."
        })

    return value.strip()


def lock_contact(contact_id):

    company_id = CompanyContact.objects.values_list(
        "company_id",
        flat=True,
    ).get(pk=contact_id)

    company = Company.objects.select_for_update().get(
        pk=company_id,
    )

    contact = CompanyContact.objects.select_for_update().get(
        pk=contact_id,
        company=company,
    )

    return company, contact


def contact_destination(contact, channel):

    if channel == Consent.Channel.EMAIL:
        return contact.email

    if channel == Consent.Channel.WHATSAPP:
        return contact.phone_number

    raise ValidationError({"channel": "Unsupported channel."})


def normalize_destination(destination, channel):

    if not isinstance(destination, str):
        raise ValidationError({
            "destination": "Invalid destination."
        })

    destination = destination.strip()

    if channel == Consent.Channel.EMAIL:
        return destination.lower()

    return destination


def write_history(
    consent,
    *,
    action,
    previous_status,
    actor,
    reason,
):

    return History.objects.create(
        consent=consent,
        action=action,
        revision=consent.revision,
        previous_status=previous_status,
        new_status=consent.status,
        destination=consent.destination,
        consent_text=consent.consent_text,
        verification_reference=consent.verification_reference,
        consented_at=consent.consented_at,
        verified_at=consent.verified_at,
        withdrawn_at=consent.withdrawn_at,
        actor=actor,
        reason=reason,
    )


def current_history_matches(consent):

    history = consent.history.filter(
        revision=consent.revision
    ).first()

    if history is None:
        return False

    return (
        history.new_status == consent.status
        and history.destination == consent.destination
        and history.consent_text == consent.consent_text
        and history.verification_reference
        == consent.verification_reference
        and history.consented_at == consent.consented_at
        and history.verified_at == consent.verified_at
        and history.withdrawn_at == consent.withdrawn_at
    )


def clear_verification(consent):

    consent.verified_at = None
    consent.verification_reference = ""


@transaction.atomic
def change_contact_consent(
    *,
    contact_id,
    channel,
    action,
    actor,
    expected_destination,
    expected_revision,
    reason,
    consent_text="",
    verification_reference="",
):

    require_permission(
        actor,
        "companies.change_companycontactconsent",
    )

    allowed_actions = {
        History.Action.GRANTED,
        History.Action.VERIFIED,
        History.Action.WITHDRAWN,
        History.Action.VERIFICATION_REVOKED,
    }

    if action not in allowed_actions:
        raise ValidationError({"action": "Invalid action."})

    if channel not in Consent.Channel.values:
        raise ValidationError({"channel": "Invalid channel."})

    if (
        type(expected_revision) is not int
        or expected_revision < 0
    ):
        raise ValidationError({
            "revision": "Invalid revision."
        })

    reason = required_text(reason, "reason", 2000)

    company, contact = lock_contact(contact_id)

    destination = contact_destination(contact, channel)

    expected_destination = normalize_destination(
        expected_destination,
        channel,
    )

    activating = action in {
        History.Action.GRANTED,
        History.Action.VERIFIED,
    }

    if activating:

        if (
            not contact.is_active
            or company.status != Company.Status.ACTIVE
        ):
            raise ValidationError(
                "Company and contact must be active."
            )

        if not destination:
            raise ValidationError(
                "No destination is available for this channel."
            )

        if expected_destination != destination:
            raise ConsentConflict(
                "Contact destination has changed."
            )

    consent = Consent.objects.select_for_update().filter(
        contact=contact,
        channel=channel,
    ).first()

    if consent is None:

        if expected_revision != 0 or not activating:
            raise ConsentConflict(
                "Consent record does not exist."
            )

        require_permission(
            actor,
            "companies.add_companycontactconsent",
        )

        consent = Consent.objects.create(
            contact=contact,
            channel=channel,
            destination=destination,
            updated_by=actor,
        )

        write_history(
            consent,
            action=History.Action.CREATED,
            previous_status="",
            actor=actor,
            reason="Created channel consent record.",
        )

    else:

        if consent.revision != expected_revision:
            raise ConsentConflict(
                "Consent was changed. Refresh and try again."
            )

        if not activating:
            if expected_destination != consent.destination:
                raise ConsentConflict(
                    "Consent destination has changed."
                )

        if activating and not current_history_matches(consent):
            raise ConsentConflict(
                "Consent audit history is inconsistent."
            )

    previous_status = consent.status

    now = timezone.now()

    if action == History.Action.GRANTED:

        if consent.status == Consent.Status.GRANTED:
            raise ConsentConflict("Consent already granted.")

        consent_text = required_text(
            consent_text,
            "consent_text",
            5000,
        )

        if (
            consent.destination != destination
            or consent.status != Consent.Status.PENDING
        ):
            clear_verification(consent)

        consent.destination = destination

        consent.status = Consent.Status.GRANTED
        consent.consent_text = consent_text
        consent.consented_at = now
        consent.withdrawn_at = None

    elif action == History.Action.VERIFIED:

        if consent.status not in [
            Consent.Status.PENDING,
            Consent.Status.GRANTED,
        ]:
            raise ConsentConflict(
                "Consent must be pending or granted."
            )

        if consent.destination != destination:
            raise ConsentConflict(
                "Consent destination does not match contact."
            )

        if consent.verified_at is not None:
            raise ConsentConflict("Destination already verified.")

        consent.verification_reference = required_text(
            verification_reference,
            "verification_reference",
            500,
        )

        consent.verified_at = now

    elif action == History.Action.WITHDRAWN:

        if consent.status == Consent.Status.WITHDRAWN:
            raise ConsentConflict("Consent already withdrawn.")

        consent.status = Consent.Status.WITHDRAWN
        consent.withdrawn_at = now

        clear_verification(consent)

    elif action == History.Action.VERIFICATION_REVOKED:

        if consent.verified_at is None:
            raise ConsentConflict(
                "No verification is available to revoke."
            )

        clear_verification(consent)

    consent.revision += 1
    consent.updated_by = actor

    consent.save()

    write_history(
        consent,
        action=action,
        previous_status=previous_status,
        actor=actor,
        reason=reason,
    )

    return consent


@transaction.atomic
def update_company_contact(
    *,
    contact_id,
    actor,
    changes,
):

    require_permission(
        actor,
        "companies.change_companycontact",
    )

    allowed_fields = {
        "name",
        "designation",
        "email",
        "phone_number",
        "is_active",
        "notes",
    }

    if not isinstance(changes, dict):
        raise ValidationError("Invalid contact changes.")

    if set(changes) - allowed_fields:
        raise ValidationError(
            "One or more contact fields cannot be modified."
        )

    _, contact = lock_contact(contact_id)

    previous_name = contact.name
    previous_email = contact.email
    previous_phone = contact.phone_number
    previous_active = contact.is_active

    for field, value in changes.items():
        setattr(contact, field, value)

    contact.updated_by = actor

    contact.save()

    name_changed = previous_name != contact.name

    deactivated = (
        previous_active and not contact.is_active
    )

    consents = Consent.objects.select_for_update().filter(
        contact=contact,
        status__in=[
            Consent.Status.PENDING,
            Consent.Status.GRANTED,
        ],
    ).order_by("pk")

    for consent in consents:

        destination_changed = (
            consent.channel == Consent.Channel.EMAIL
            and previous_email != contact.email
        ) or (
            consent.channel == Consent.Channel.WHATSAPP
            and previous_phone != contact.phone_number
        )

        if not (
            name_changed
            or deactivated
            or destination_changed
        ):
            continue

        previous_status = consent.status

        consent.status = Consent.Status.INVALIDATED
        consent.revision += 1
        consent.updated_by = actor

        clear_verification(consent)

        consent.save()

        write_history(
            consent,
            action=History.Action.INVALIDATED,
            previous_status=previous_status,
            actor=actor,
            reason=(
                "Contact identity, destination or "
                "active status changed."
            ),
        )

    return contact



def recipient_snapshot(consent, contact, company):

    if (
        company.status != Company.Status.ACTIVE
        or not contact.is_active
        or consent.status != Consent.Status.GRANTED
        or consent.consented_at is None
        or consent.verified_at is None
        or consent.withdrawn_at is not None
    ):
        return None

    destination = contact_destination(
        contact,
        consent.channel,
    )

    if (
        not destination
        or destination != consent.destination
        or not consent.consent_text.strip()
        or not consent.verification_reference.strip()
        or not current_history_matches(consent)
    ):
        return None

    return {
        "company_id": company.pk,
        "contact_id": contact.pk,
        "consent_id": consent.pk,
        "consent_revision": consent.revision,
        "channel": consent.channel,
        "recipient_key": f"CONTACT:{contact.pk}",
        "recipient_address": destination,
    }


def get_eligible_recipients(company_id):

    consents = Consent.objects.filter(
        contact__company_id=company_id,
        contact__company__status=Company.Status.ACTIVE,
        contact__is_active=True,
        status=Consent.Status.GRANTED,
        consented_at__isnull=False,
        verified_at__isnull=False,
        withdrawn_at__isnull=True,
    ).select_related(
        "contact",
        "contact__company",
    ).order_by("contact_id", "channel")

    recipients = []

    for consent in consents:

        snapshot = recipient_snapshot(
            consent,
            consent.contact,
            consent.contact.company,
        )

        if snapshot is not None:
            recipients.append(snapshot)

    return recipients


@transaction.atomic
def revalidate_recipient(
    *,
    company_id,
    contact_id,
    consent_id,
    consent_revision,
    channel,
    recipient_key,
    recipient_address,
):

    for value in [
        company_id,
        contact_id,
        consent_id,
        consent_revision,
    ]:

        if type(value) is not int or value < 1:
            return False

    if channel not in Consent.Channel.values:
        return False

    if (
        not isinstance(recipient_address, str)
        or not recipient_address
        or recipient_key != f"CONTACT:{contact_id}"
    ):
        return False

    try:

        company, contact = lock_contact(contact_id)

    except (
        Company.DoesNotExist,
        CompanyContact.DoesNotExist,
    ):

        return False

    if company.pk != company_id:
        return False

    consent = Consent.objects.select_for_update().filter(
        pk=consent_id,
        contact=contact,
        channel=channel,
    ).first()

    if consent is None:
        return False

    current = recipient_snapshot(
        consent,
        contact,
        company,
    )

    if current is None:
        return False

    return current == {
        "company_id": company_id,
        "contact_id": contact_id,
        "consent_id": consent_id,
        "consent_revision": consent_revision,
        "channel": channel,
        "recipient_key": recipient_key,
        "recipient_address": recipient_address,
    }
