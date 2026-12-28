from celery import shared_task
from django.utils import timezone

from notifications.models import NotificationLog
from notifications.services import deliver_notification


@shared_task(bind=True, name="notifications.send_whatsapp_notification", acks_late=True, reject_on_worker_lost=True)
def send_whatsapp_notification(self, notification_id):
    record, sent = deliver_notification(notification_id)
    if record.status == NotificationLog.Status.RETRY_WAIT and record.next_retry_at:
        countdown = max(0, int((record.next_retry_at - timezone.now()).total_seconds()))
        try:
            self.apply_async(args=[notification_id], countdown=countdown)
        except Exception:
            # Persistent retry state is recovered by the management command.
            pass
    return {"notification_id": record.id, "status": record.status, "sent": sent}


@shared_task(
    name="notifications.execute_mock_company_delivery",
    acks_late=True,
    reject_on_worker_lost=True,
)
def execute_mock_company_delivery_task(delivery_id):
    from notifications.company_delivery_execution import (
        execute_mock_delivery,
    )

    return execute_mock_delivery(delivery_id)


@shared_task(
    name="notifications.execute_due_mock_deliveries",
    acks_late=True,
    reject_on_worker_lost=True,
)
def execute_due_mock_deliveries_task():

    from django.conf import settings

    from notifications.company_delivery_automation import (
        execute_due_mock_deliveries,
    )

    if not getattr(
        settings,
        "COMPANY_MOCK_DELIVERY_AUTOMATION_ENABLED",
        False,
    ):
        return {
            "status": "DISABLED",
            "external_delivery": False,
        }

    return execute_due_mock_deliveries(limit=100)


@shared_task(
    name="notifications.execute_recipient_maintenance",
    acks_late=True,
    reject_on_worker_lost=True,
)
def execute_recipient_maintenance_task():

    from django.conf import settings

    from notifications.company_recipient_automation import (
        execute_recipient_maintenance,
    )

    if not getattr(
        settings,
        "COMPANY_RECIPIENT_MAINTENANCE_ENABLED",
        False,
    ):
        return {
            "status": "DISABLED",
            "external_delivery": False,
        }

    return execute_recipient_maintenance(limit=100)


@shared_task(
    name="notifications.execute_due_test_deliveries",
    acks_late=True,
    reject_on_worker_lost=True,
)
def execute_due_test_deliveries_task():

    from notifications.company_test_automation import (
        execute_due_test_deliveries,
    )

    return execute_due_test_deliveries(limit=10)
