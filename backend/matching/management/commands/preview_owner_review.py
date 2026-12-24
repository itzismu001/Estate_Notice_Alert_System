import json
from django.core.management.base import BaseCommand
from properties.models import Property
from notices.models import Notice
from matching.services.owner_review import owner_review


class Command(BaseCommand):
    help = "Local read-only owner comparison. Source text is hidden by default."

    def add_arguments(self, parser):
        parser.add_argument("property_code")
        parser.add_argument("notice_id", type=int)
        parser.add_argument("--show-source", action="store_true")

    def handle(self, *args, **options):
        prop = Property.objects.get(property_code=options["property_code"])
        notice = Notice.objects.get(pk=options["notice_id"])
        report = owner_review(prop, notice)
        if not options["show_source"]:
            for owner in report["owners"]:
                owner.pop("source_text")
        return json.dumps(report, ensure_ascii=False, indent=2)
