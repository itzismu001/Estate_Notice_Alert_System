"""Preview or add inactive Karnataka newspaper candidates; never schedule downloads."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from sources.models import Source
from sources.karnataka_catalogue import KARNATAKA_EDITIONS, CANDIDATE_NOTES


class Command(BaseCommand):
    help = "Preview Karnataka newspaper candidates; --apply creates only missing inactive sources."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Create missing inactive candidates.")

    def handle(self, *args, **options):
        apply = options["apply"]
        self.stdout.write("MODE: APPLY" if apply else "MODE: PREVIEW (no database writes)")
        names = [entry.name.casefold() for entry in KARNATAKA_EDITIONS]
        if len(names) != len(set(names)):
            raise CommandError("Duplicate names in the static Karnataka catalogue.")

        def scan():
            created, unchanged, planned = 0, 0, 0
            for entry in KARNATAKA_EDITIONS:
                # Case-insensitive existence check protects existing rows. Never
                # update any pre-existing active, inactive or non-newspaper row.
                existing = list(Source.objects.filter(name__iexact=entry.name)[:2])
                if existing:
                    if len(existing) != 1 or existing[0].source_type != Source.SourceType.NEWSPAPER:
                        raise CommandError(f"Existing source name conflict: {entry.name}. No candidates applied.")
                    unchanged += 1
                    self.stdout.write(f"UNCHANGED | {existing[0].name} | active={existing[0].is_active}")
                    continue
                if not apply:
                    planned += 1
                    self.stdout.write(f"WOULD ADD INACTIVE | {entry.name} | {entry.language}")
                    continue
                obj, was_created = Source.objects.get_or_create(
                    name=entry.name,
                    defaults={
                        "source_type": Source.SourceType.NEWSPAPER,
                        "website_url": entry.website_url,
                        "region": "Karnataka",
                        "language": entry.language,
                        "is_active": False,
                        "access_notes": CANDIDATE_NOTES,
                    },
                )
                if not was_created:
                    if obj.source_type != Source.SourceType.NEWSPAPER:
                        raise CommandError(f"Concurrent source name conflict: {entry.name}.")
                    unchanged += 1
                    self.stdout.write(f"UNCHANGED | {obj.name} | active={obj.is_active}")
                    continue
                created += 1
                self.stdout.write(f"ADDED INACTIVE | {obj.name} | {obj.language}")
            return created, unchanged, planned

        if apply:
            with transaction.atomic():
                created, unchanged, planned = scan()
        else:
            created, unchanged, planned = scan()
        self.stdout.write(f"Candidates: {len(KARNATAKA_EDITIONS)} | Added: {created} | Unchanged: {unchanged} | Would add: {planned}")
        self.stdout.write("No schedules created. No external downloads or notifications.")
