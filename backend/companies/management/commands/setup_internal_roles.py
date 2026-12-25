from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from companies.services.internal_roles import (
    ROLE_GROUPS,
    ROLE_PERMISSIONS,
)


class Command(BaseCommand):

    help = "Configure EstateGuard internal permission groups."

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Apply permission changes to the database.",
        )

    def resolve_permissions(self, names):
        permissions = []

        for name in sorted(names):
            app, codename = name.split(".", 1)

            matches = list(
                Permission.objects.filter(
                    content_type__app_label=app,
                    codename=codename,
                )
            )

            if len(matches) != 1:
                raise CommandError(
                    f"Missing or ambiguous permission: {name}"
                )

            permissions.append(matches[0])

        return permissions

    @transaction.atomic
    def handle(self, *args, **options):

        apply = options["apply"]

        resolved = {
            role: self.resolve_permissions(names)
            for role, names in ROLE_PERMISSIONS.items()
        }

        self.stdout.write(
            "MODE: APPLY" if apply else "MODE: DRY RUN"
        )

        for role, group_name in ROLE_GROUPS.items():

            permissions = resolved[role]
            target_ids = {p.pk for p in permissions}

            group = Group.objects.select_for_update().filter(
                name=group_name
            ).first()

            current_ids = set()

            if group:
                current_ids = set(
                    group.permissions.values_list(
                        "id", flat=True
                    )
                )

            additions = target_ids - current_ids
            removals = current_ids - target_ids

            self.stdout.write(f"\nRole: {role}")
            self.stdout.write(f"Group: {group_name}")
            self.stdout.write(
                f"Expected permissions: {len(target_ids)}"
            )
            self.stdout.write(
                f"Permissions to add: {len(additions)}"
            )
            self.stdout.write(
                f"Permissions to remove: {len(removals)}"
            )

            if not apply:
                continue

            if (
                group
                and group.user_set.exists()
                and (additions or removals)
            ):
                raise CommandError(
                    f"Group {group_name} has assigned users. "
                    "Permission changes require separate review."
                )

            if group is None:
                group, _ = Group.objects.get_or_create(
                    name=group_name
                )

            group.permissions.set(permissions)

            self.stdout.write(
                self.style.SUCCESS("Group synchronized.")
            )

        if apply:
            self.stdout.write(
                self.style.SUCCESS(
                    "\nINTERNAL ROLE SETUP COMPLETED"
                )
            )
        else:
            self.stdout.write(
                "\nDRY RUN COMPLETED. No permissions changed."
            )
