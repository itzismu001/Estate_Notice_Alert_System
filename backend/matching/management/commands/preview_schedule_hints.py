from django.core.management.base import BaseCommand, CommandError
from notices.models import Notice
from matching.services.association_suggestions import suggest_notice_associations
import json


class Command(BaseCommand):
    help = "Preview unverified schedule hints for one notice. Does not write records."

    def add_arguments(self, parser):
        parser.add_argument("notice_id", type=int)

    def handle(self, *args, **options):
        try:
            notice = Notice.objects.get(pk=options["notice_id"])
        except Notice.DoesNotExist as exc:
            raise CommandError("Notice not found in this database") from exc
        report = suggest_notice_associations(notice)
        return json.dumps(report, ensure_ascii=False, indent=2)
