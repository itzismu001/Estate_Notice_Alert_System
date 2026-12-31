"""Controlled, read-only internal web preview of the independent OCR engine."""

import os
from pathlib import Path

from django.conf import settings
from django.shortcuts import get_object_or_404

from rest_framework import serializers
from rest_framework.response import Response

from companies.company_draft_api import StrictInput
from companies.internal_permissions import IsInternalManager
from companies.newspaper_api import (
    InspectionEndpoint, InspectionPermission, NOTICE_PERMISSIONS,
)
from notices.models import Notice, NoticeEntity, NoticePage
from notices.services.ocr_recommendation import (
    IDENTIFIER_TYPES, recommend_secondary_ocr,
)
from notices.services.secondary_ocr_preview import (
    SecondaryOCRPreviewError, preview_notice_page,
)
from notices.services.secondary_ocr_slot import (
    OCRPreviewBusy, OCRPreviewUnavailable, preview_slot,
)


WEB_TIMEOUT = 45


class SecondaryOCRInput(StrictInput):
    expected_updated_at = serializers.DateTimeField()


def enabled():
    return getattr(
        settings,
        "ESTATEGUARD_SECONDARY_OCR_WEB_PREVIEW_ENABLED",
        os.getenv("ESTATEGUARD_SECONDARY_OCR_WEB_PREVIEW") == "1",
    ) is True


def snapshot(page):
    dp = page.document_page
    return (
        page.notice.updated_at, page.document_page_id,
        page.coordinate_format, page.coordinate_unit, page.bounding_box,
        dp.page_number, dp.document.file_path, dp.document.file_hash,
    )


def reply(data, status=200, **headers):
    return Response(data, status=status, headers={"Cache-Control": "no-store", **headers})


class InternalSecondaryOCRPreviewView(InspectionEndpoint):
    permission_classes = [InspectionPermission, IsInternalManager]
    http_method_names = ["get", "post", "options"]
    required_permissions = (
        *NOTICE_PERMISSIONS,
        "notices.change_notice",
        "notices.view_noticepage",
        "notices.view_noticeentity",
        "documents.view_documentpage",
        "documents.view_sourcedocument",
    )

    def get(self, request, pk, page_id):
        """Cheap, read-only advisory for the selected page."""
        if not enabled():
            return reply({"detail": "Web OCR preview is disabled."}, 503)

        page = get_object_or_404(
            NoticePage.objects.select_related("notice"), pk=page_id, notice_id=pk,
        )
        if page.notice.status != Notice.Status.NEEDS_REVIEW:
            return reply({"detail": "Recommendations are for notices awaiting review."}, 409)

        identifiers = NoticeEntity.objects.filter(
            notice_id=pk, entity_type__in=IDENTIFIER_TYPES,
        ).values("value", "confidence")
        advisory = recommend_secondary_ocr(
            page_text=page.extracted_text, identifiers=identifiers,
        )
        advisory.update({
            "notice_id": pk,
            "notice_page_id": page_id,
            "notice_updated_at": page.notice.updated_at,
        })
        return reply(advisory)

    def post(self, request, pk, page_id):
        serializer = SecondaryOCRInput(data=request.data)
        serializer.is_valid(raise_exception=True)

        # This pilot is never enabled implicitly, even for system owners.
        if not enabled():
            return reply({"detail": "Web OCR preview is disabled."}, 503)

        pages = NoticePage.objects.select_related("notice", "document_page__document")
        page = get_object_or_404(pages, pk=page_id, notice_id=pk)
        expected = serializer.validated_data["expected_updated_at"]
        if page.notice.updated_at != expected:
            return reply({"detail": "Notice changed. Reload before running OCR."}, 409)
        before = snapshot(page)

        lab = Path(getattr(
            settings, "ESTATEGUARD_SECONDARY_OCR_LAB", Path.home() / "estate-ocr-lab"
        )).expanduser()

        try:
            with preview_slot(lab):
                result = preview_notice_page(
                    notice_page=page,
                    media_root=settings.MEDIA_ROOT,
                    python_executable=lab / "venv/bin/python",
                    model_dir=lab / "models",
                    dpi=600,
                    timeout=WEB_TIMEOUT,
                )
                # Do not expose a preview as current if the evidence changed
                # while the expensive operation was running.
                current = get_object_or_404(pages, pk=page_id, notice_id=pk)
                if snapshot(current) != before:
                    return reply({"detail": "Notice changed during OCR. Reload and try again."}, 409)

                result["existing_property_entities"] = list(
                    NoticeEntity.objects.filter(
                        notice_id=pk,
                        entity_type__in=[
                            "SURVEY_NUMBER", "PROPERTY_NUMBER", "PLOT_NUMBER",
                            "SUBDIVISION_NUMBER", "TP_NUMBER",
                        ],
                    ).order_by("pk").values("id", "entity_type", "value", "confidence")
                )
                result["notice_updated_at"] = current.notice.updated_at
        except OCRPreviewBusy as exc:
            return reply({"detail": str(exc)}, 429, **{"Retry-After": "10"})
        except OCRPreviewUnavailable as exc:
            return reply({"detail": str(exc)}, 503)
        except SecondaryOCRPreviewError as exc:
            return reply({"detail": str(exc)}, 503)

        return reply(result)
