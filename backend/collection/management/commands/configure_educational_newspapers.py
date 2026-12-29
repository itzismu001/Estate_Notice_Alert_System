"""Enable only existing TEST ONLY source records; no downloads or dispatches."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from collection.models import ScheduledCollectionSource
from collection.services.educational_indupaper import EDITIONS, require_educational_environment
from sources.models import Source


class Command(BaseCommand):
    help = "Configure isolated educational newspaper schedules (dry run by default)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--disable", action="store_true", help="Disable educational schedules.")

    def handle(self, *args, **options):
        # Disabling must be possible even after clearing the opt-in flag,
        # but never touch a different database.
        if options["disable"]:
            from django.db import connection

            if connection.settings_dict.get("NAME") != "estate_notice_phase1_combined":
                raise CommandError("Expected isolated combined development database.")
            schedules = ScheduledCollectionSource.objects.filter(source__name__in=EDITIONS)
            if options["apply"]:
                count = schedules.update(is_enabled=False)
            else:
                count = schedules.count()
            self.stdout.write(f"Educational schedules {'disabled' if options['apply'] else 'to disable'}: {count}")
            return

        try:
            require_educational_environment()
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        with transaction.atomic():
            sources = {
                source.name: source
                for source in Source.objects.select_for_update().filter(name__in=EDITIONS)
            }
            for name in EDITIONS:
                source = sources.get(name)
                if (
                    source is None
                    or source.source_type != Source.SourceType.NEWSPAPER
                    or source.region != "Karnataka"
                    or not source.is_active
                ):
                    raise CommandError(f"Missing or inactive existing Karnataka test source: {name}")
            for name in EDITIONS:
                source = sources[name]
                schedule = ScheduledCollectionSource.objects.filter(source=source).first()
                if schedule is None:
                    schedule = ScheduledCollectionSource(source=source)
                schedule.provider = ScheduledCollectionSource.Provider.INDUPAPER
                schedule.timezone = "Asia/Kolkata"
                schedule.is_enabled = True
                schedule.full_clean()
                if options["apply"]:
                    schedule.save()
                self.stdout.write(f"{'ENABLED' if options['apply'] else 'WOULD ENABLE'} | {name}")
        self.stdout.write("No downloads, tasks, or notifications were dispatched.")
