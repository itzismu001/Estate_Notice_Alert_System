from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import BaseCommand, CommandError

from companies.models import InternalAccountInvitation

from companies.services.internal_invitations import (
    InvitationConflict,
    issue_invitation,
    revoke_invitation,
)


class Command(BaseCommand):

    help = "Issue or revoke EstateGuard account invitations."

    def add_arguments(self, parser):
        parser.add_argument(
            "action",
            choices=["issue", "revoke"],
        )

        parser.add_argument("--actor", required=True)
        parser.add_argument("--email")
        parser.add_argument(
            "--role",
            choices=["MANAGER", "EMPLOYEE"],
        )
        parser.add_argument("--hours", type=int, default=24)
        parser.add_argument("--invitation-id", type=int)

    def handle(self, *args, **options):

        User = get_user_model()

        try:
            actor = User.objects.get(
                username=options["actor"]
            )

            if options["action"] == "issue":

                if not options["email"] or not options["role"]:
                    raise CommandError(
                        "Email and role are required."
                    )

                invitation, code = issue_invitation(
                    actor=actor,
                    email=options["email"],
                    role=options["role"],
                    ttl_hours=options["hours"],
                )

                self.stdout.write(
                    self.style.SUCCESS("Invitation created.")
                )

                self.stdout.write(
                    f"Invitation ID: {invitation.pk}"
                )

                self.stdout.write(
                    f"Expires: {invitation.expires_at}"
                )

                self.stdout.write(
                    f"Private invitation code: {code}"
                )

            else:

                if not options["invitation_id"]:
                    raise CommandError(
                        "Invitation ID is required."
                    )

                revoke_invitation(
                    actor=actor,
                    invitation_id=options["invitation_id"],
                )

                self.stdout.write(
                    self.style.SUCCESS("Invitation revoked.")
                )

        except (
            User.DoesNotExist,
            InternalAccountInvitation.DoesNotExist,
            ValidationError,
            PermissionDenied,
            InvitationConflict,
        ) as exc:
            raise CommandError(str(exc)) from exc
