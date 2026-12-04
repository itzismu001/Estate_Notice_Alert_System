import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from notices.models import Notice
from notifications.models import NotificationLog, WhatsAppSubscription
from notifications.provider import NotificationProviderError, get_whatsapp_provider


logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 5


def retry_delay(attempt_count):
    return min(30 * (2 ** max(attempt_count - 1, 0)), 900)


@transaction.atomic
def queue_approved_notice_notifications(notice_id):
    notice = Notice.objects.select_for_update().filter(pk=notice_id, status=Notice.Status.APPROVED).first()
    if notice is None:
        return []
    from searches.models import SavedSearchMatch
    user_ids = SavedSearchMatch.objects.filter(
        notice=notice, saved_search__is_active=True,
    ).values_list("saved_search__user_id", flat=True).distinct()
    subscriptions = WhatsAppSubscription.objects.filter(
        user_id__in=user_ids, is_active=True, is_opted_in=True,
        is_verified=True, opted_out_at__isnull=True,
    )
    records = []
    for subscription in subscriptions:
        record, _ = NotificationLog.objects.get_or_create(
            subscription=subscription, notice=notice,
            defaults={"max_attempts": MAX_ATTEMPTS},
        )
        records.append(record)
    def publish():
        from notifications.tasks import send_whatsapp_notification
        for record in records:
            try:
                send_whatsapp_notification.delay(record.pk)
            except Exception:
                logger.warning("Notification %s remains queued for recovery", record.pk)
    transaction.on_commit(publish)
    return records


def _eligibility_error(record):
    if record.notice.status != Notice.Status.APPROVED:
        return "Notice is no longer approved."
    sub = record.subscription
    if not (sub.is_active and sub.is_opted_in and sub.is_verified and sub.opted_out_at is None):
        return "WhatsApp subscription is not eligible for delivery."
    return ""


def deliver_notification(notification_id, *, provider=None):
    """Persist claim and outcome around a provider call; provider acceptance is not exactly-once delivery."""
    with transaction.atomic():
        record = NotificationLog.objects.select_for_update().select_related("subscription", "notice").get(pk=notification_id)
        if record.status in (NotificationLog.Status.SUBMITTING, NotificationLog.Status.SENT, NotificationLog.Status.DELIVERED, NotificationLog.Status.FAILED):
            return record, False
        if record.next_retry_at and record.next_retry_at > timezone.now():
            return record, False
        eligibility_error = _eligibility_error(record)
        if eligibility_error:
            record.status = NotificationLog.Status.FAILED
            record.error_message = eligibility_error
            record.failed_at = timezone.now()
            record.save(update_fields=["status", "error_message", "failed_at", "updated_at"])
            return record, False
        if record.attempt_count >= record.max_attempts:
            record.status = NotificationLog.Status.FAILED
            record.failed_at = timezone.now()
            record.error_message = "Notification retry limit reached."
            record.save(update_fields=["status", "failed_at", "error_message", "updated_at"])
            return record, False
        record.status = NotificationLog.Status.SUBMITTING
        record.attempt_count += 1
        record.next_retry_at = None
        record.save(update_fields=["status", "attempt_count", "next_retry_at", "updated_at"])
        subscription, notice = record.subscription, record.notice
        attempt = record.attempt_count

    try:
        result = (provider or get_whatsapp_provider()).send(phone_number=subscription.phone_number, notice=notice)
    except Exception as error:
        safe_error = str(error) if isinstance(error, NotificationProviderError) else "WhatsApp provider request failed."
        with transaction.atomic():
            record = NotificationLog.objects.select_for_update().get(pk=notification_id)
            if record.status != NotificationLog.Status.SUBMITTING:
                return record, False
            record.error_message = safe_error[:500]
            if attempt >= record.max_attempts:
                record.status = NotificationLog.Status.FAILED
                record.failed_at = timezone.now()
                record.next_retry_at = None
            else:
                record.status = NotificationLog.Status.RETRY_WAIT
                record.next_retry_at = timezone.now() + timedelta(seconds=retry_delay(attempt))
            record.provider_response = {"accepted": False}
            record.save(update_fields=["status", "error_message", "failed_at", "next_retry_at", "provider_response", "updated_at"])
            return record, False

    with transaction.atomic():
        record = NotificationLog.objects.select_for_update().get(pk=notification_id)
        if record.status != NotificationLog.Status.SUBMITTING:
            return record, False
        record.status = NotificationLog.Status.SENT
        record.provider_message_id = result.message_id[:255]
        record.sent_at = timezone.now()
        record.error_message = ""
        record.provider_response = result.response
        record.save(update_fields=["status", "provider_message_id", "sent_at", "error_message", "provider_response", "updated_at"])
        return record, True


def recover_notification_deliveries(*, limit=100, dry_run=True):
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Limit must be between 1 and 1000.")
    now = timezone.now()
    pending = list(NotificationLog.objects.filter(status=NotificationLog.Status.PENDING).order_by("created_at", "id")[:limit])
    due = list(NotificationLog.objects.filter(status=NotificationLog.Status.RETRY_WAIT, next_retry_at__lte=now).order_by("next_retry_at", "id")[:max(0, limit-len(pending))])
    stale_cutoff = now - timedelta(seconds=300)
    interrupted = list(NotificationLog.objects.filter(status=NotificationLog.Status.SUBMITTING, updated_at__lte=stale_cutoff).order_by("updated_at", "id")[:max(0, limit-len(pending)-len(due))])
    records = pending + due + interrupted
    if not dry_run:
        from notifications.tasks import send_whatsapp_notification
        for item in interrupted:
            with transaction.atomic():
                record = NotificationLog.objects.select_for_update().get(pk=item.pk)
                if record.status != NotificationLog.Status.SUBMITTING or record.updated_at > stale_cutoff:
                    continue
                if record.attempt_count >= record.max_attempts:
                    record.status = NotificationLog.Status.FAILED
                    record.failed_at = now
                    record.next_retry_at = None
                else:
                    record.status = NotificationLog.Status.RETRY_WAIT
                    record.next_retry_at = now + timedelta(seconds=retry_delay(record.attempt_count))
                    record.error_message = "Previous delivery attempt was interrupted; provider outcome is unknown."
                record.save(update_fields=["status", "failed_at", "next_retry_at", "error_message", "updated_at"])
        for record in records:
            countdown = 0
            if record in interrupted:
                record.refresh_from_db()
                if record.status == NotificationLog.Status.FAILED:
                    continue
                if record.next_retry_at:
                    countdown = max(0, int((record.next_retry_at - now).total_seconds()))
            try:
                send_whatsapp_notification.apply_async(args=[record.pk], countdown=countdown)
            except Exception:
                logger.warning("Notification %s could not be queued", record.pk)
    return {"dry_run": dry_run, "selected": len(records), "notification_ids": [r.pk for r in records], "interrupted": len(interrupted)}
