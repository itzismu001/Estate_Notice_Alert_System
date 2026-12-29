import json

from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError

from notifications.models import CompanyAlertDelivery
from notifications.company_test_safety import require_test_delivery
from notifications.company_test_execution import execute_test_delivery


class Command(BaseCommand):

    help = "Preview or execute one allowlisted test notification."

    def add_arguments(self, parser):
        parser.add_argument("--delivery-id", type=int, required=True)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):

        delivery_id = options["delivery_id"]

        try:
            delivery = CompanyAlertDelivery.objects.get(
                pk=delivery_id
            )

            if not options["apply"]:
                self.stdout.write(json.dumps({
                    "dry_run": True,
                    "delivery_id": delivery.pk,
                    "alert_id": delivery.alert_id,
                    "channel": delivery.channel,
                    "status": delivery.status,
                    "attempt_count": delivery.attempt_count,
                    "external_delivery": False,
                }, indent=2))
                return

            require_test_delivery(
                channel=delivery.channel,
                recipient=delivery.recipient_address,
                alert_id=delivery.alert_id,
            )

            result = execute_test_delivery(delivery_id)

            self.stdout.write(json.dumps(result, indent=2))

        except CompanyAlertDelivery.DoesNotExist:
            raise CommandError("Delivery does not exist.")

        except ValidationError as exc:
            raise CommandError("; ".join(exc.messages))
