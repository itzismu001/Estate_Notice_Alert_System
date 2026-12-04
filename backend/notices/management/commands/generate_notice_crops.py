from django.core.management.base import BaseCommand

from notices.models import NoticePage

from notices.services.notice_crop_service import (
    generate_notice_crop,
    resolve_media_path,
)


class Command(BaseCommand):

    help = "Generate cropped images for detected notices."

    def add_arguments(self, parser):

        parser.add_argument(
            "--document-id",
            type=int,
        )

        parser.add_argument(
            "--limit",
            type=int,
            default=100,
        )

    def handle(self, *args, **options):

        queryset = NoticePage.objects.select_related(
            "document_page__document"
        ).order_by("id")

        document_id = options["document_id"]

        if document_id:

            queryset = queryset.filter(
                document_page__document_id=document_id
            )

        generated = 0
        skipped = 0
        failed = 0

        for notice_page in queryset[:options["limit"]]:

            try:

                if notice_page.crop_image_path:

                    existing = resolve_media_path(
                        notice_page.crop_image_path
                    )

                    if existing.is_file():
                        skipped += 1
                        continue

                path = generate_notice_crop(
                    notice_page
                )

                generated += 1

                self.stdout.write(
                    self.style.SUCCESS(
                        f"Generated notice {notice_page.notice_id}: "
                        f"{path.name}"
                    )
                )

            except Exception as error:

                failed += 1

                self.stderr.write(
                    f"Notice page {notice_page.id}: {error}"
                )

        self.stdout.write(
            "\n===== CROP GENERATION SUMMARY ====="
        )

        self.stdout.write(f"Generated: {generated}")
        self.stdout.write(f"Skipped: {skipped}")
        self.stdout.write(f"Failed: {failed}")
