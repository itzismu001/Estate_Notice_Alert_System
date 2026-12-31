"""Owner/operator CLI for a read-only secondary OCR preview."""

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from notices.models import NoticeEntity, NoticePage
from notices.services.secondary_ocr_preview import (
    SecondaryOCRPreviewError,
    preview_notice_page,
)


class Command(BaseCommand):
    help = "Preview isolated EasyOCR evidence for one notice page without writing records."

    def add_arguments(self, parser):
        lab = Path.home() / "estate-ocr-lab"
        parser.add_argument("--notice-id", type=int, required=True)
        parser.add_argument("--page-sequence", type=int, default=1)
        parser.add_argument("--dpi", type=int, default=600)
        parser.add_argument("--ocr-python", default=str(lab / "venv/bin/python"))
        parser.add_argument("--model-dir", default=str(lab / "models"))
        parser.add_argument("--include-all-regions", action="store_true")

    def handle(self, *args, **options):
        try:
            page = NoticePage.objects.select_related(
                "document_page__document"
            ).get(
                notice_id=options["notice_id"],
                page_sequence=options["page_sequence"],
            )
        except NoticePage.DoesNotExist:
            raise CommandError("Notice page does not exist.") from None
        except NoticePage.MultipleObjectsReturned:
            raise CommandError("Notice page selection is ambiguous.") from None

        try:
            preview = preview_notice_page(
                notice_page=page,
                media_root=settings.MEDIA_ROOT,
                python_executable=options["ocr_python"],
                model_dir=options["model_dir"],
                dpi=options["dpi"],
                include_all=options["include_all_regions"],
            )
        except SecondaryOCRPreviewError as exc:
            raise CommandError(str(exc)) from exc

        preview["existing_property_entities"] = list(
            NoticeEntity.objects.filter(
                notice_id=page.notice_id,
                entity_type__in=[
                    "SURVEY_NUMBER", "PROPERTY_NUMBER", "PLOT_NUMBER",
                    "SUBDIVISION_NUMBER", "TP_NUMBER",
                ],
            ).order_by("pk").values("id", "entity_type", "value", "confidence")
        )
        self.stdout.write(json.dumps(preview, ensure_ascii=False, indent=2))
