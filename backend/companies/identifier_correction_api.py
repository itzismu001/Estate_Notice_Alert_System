"""Human-reviewed correction of an existing property identifier."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response

from companies.company_draft_api import StrictInput
from companies.internal_permissions import IsInternalManager
from companies.newspaper_api import (
    InspectionEndpoint, InspectionPermission, NOTICE_PERMISSIONS,
)
from notices.models import Notice, NoticeEntity, NoticePage
from notices.serializers import NoticeEntitySerializer
from notices.services.entity_correction import (
    EntityCorrectionConflict, correct_notice_entity,
)


IDENTIFIER_TYPES = frozenset({
    "SURVEY_NUMBER", "PROPERTY_NUMBER", "PLOT_NUMBER",
    "SUBDIVISION_NUMBER", "TP_NUMBER",
})


class IdentifierCorrectionInput(StrictInput):
    entity_id = serializers.IntegerField(min_value=1)
    page_id = serializers.IntegerField(min_value=1)
    expected_updated_at = serializers.DateTimeField()
    expected_value = serializers.CharField(trim_whitespace=False, max_length=10000)
    new_value = serializers.CharField(max_length=2000, allow_blank=False)
    reason = serializers.CharField(max_length=4500, allow_blank=False)
    confirmed_original = serializers.BooleanField()

    def validate_confirmed_original(self, value):
        if value is not True:
            raise serializers.ValidationError("Inspect the original notice before correcting.")
        return value


class InternalIdentifierCorrectionView(InspectionEndpoint):
    permission_classes = [InspectionPermission, IsInternalManager]
    http_method_names = ["post", "options"]
    required_permissions = (
        *NOTICE_PERMISSIONS,
        "notices.change_notice",
        "notices.view_noticepage",
        "notices.view_noticeentity",
        "notices.view_reviewhistory",
        "documents.view_documentpage",
    )

    @transaction.atomic
    def post(self, request, pk):
        serializer = IdentifierCorrectionInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data

        # Follow the same locking order as the existing correction/review services.
        notice = get_object_or_404(Notice.objects.select_for_update(), pk=pk)
        if notice.status != Notice.Status.NEEDS_REVIEW:
            return Response({"detail": "Only notices awaiting review can be corrected."}, status=409)
        if notice.updated_at != values["expected_updated_at"]:
            return Response({"detail": "Notice changed. Reload before correcting."}, status=409)

        page = get_object_or_404(
            NoticePage.objects.select_for_update(), pk=values["page_id"], notice_id=pk,
        )
        entity = get_object_or_404(
            NoticeEntity.objects.select_for_update(), pk=values["entity_id"], notice_id=pk,
        )
        if entity.entity_type not in IDENTIFIER_TYPES:
            return Response({"detail": "Only existing property identifiers can be corrected here."}, status=400)

        # The reviewer attests to the original evidence; the alternative OCR
        # reading is never accepted as a verified input or confidence upgrade.
        reason = (
            f"Reviewer confirmed inspecting original notice page record #{page.pk}. "
            f"{values['reason']}"
        )
        try:
            entity = correct_notice_entity(
                notice_id=pk,
                entity_id=entity.pk,
                reviewer=request.user,
                expected_value=values["expected_value"],
                new_value=values["new_value"],
                reason=reason,
            )
        except EntityCorrectionConflict as exc:
            return Response({"detail": str(exc)}, status=409)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=403)

        # Invalidate stale review forms, including forms in another browser.
        # The service above records the audit history and preserves OCR evidence.
        notice.save(update_fields=["updated_at"])

        return Response({
            "notice_id": pk,
            "notice_status": notice.status,
            "updated_at": notice.updated_at,
            "entity": NoticeEntitySerializer(entity).data,
            "requires_property_verification": True,
            "automatic_alert_allowed": False,
        }, headers={"Cache-Control": "no-store"})
