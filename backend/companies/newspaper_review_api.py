"""Restricted internal notice review and crop inspection."""

from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from companies.company_draft_api import StrictInput
from companies.internal_permissions import IsInternalManager

from companies.newspaper_api import (
    InspectionEndpoint,
    InspectionPermission,
    NOTICE_PERMISSIONS,
)

from notices.models import Notice, NoticePage

from notices.crop_api import NoticeCropView

from notices.services.review_service import (
    NoticeReviewConflict,
    review_notice,
)


class InternalNoticeConflict(APIException):

    status_code = 409

    default_detail = (
        "The notice changed or has already been reviewed."
    )


class NoticeReviewInput(StrictInput):

    new_status = serializers.ChoiceField(
        choices=[
            Notice.Status.APPROVED,
            Notice.Status.REJECTED,
        ]
    )

    comments = serializers.CharField(
        max_length=5000,
        allow_blank=False,
    )

    expected_updated_at = serializers.DateTimeField()


class InternalNoticeCropView(InspectionEndpoint):

    required_permissions = (
        *NOTICE_PERMISSIONS,
        "notices.view_noticepage",
        "documents.view_documentpage",
    )

    def get(self, request, pk, page_id):

        get_object_or_404(
            NoticePage.objects.only("pk"),
            pk=page_id,
            notice_id=pk,
        )

        return NoticeCropView.get(
            self,
            request,
            page_id=page_id,
        )


class InternalNoticeReviewView(InspectionEndpoint):

    permission_classes = [
        InspectionPermission,
        IsInternalManager,
    ]

    http_method_names = ["post", "options"]

    required_permissions = (
        *NOTICE_PERMISSIONS,
        "notices.change_notice",
        "notices.view_reviewhistory",
    )

    @transaction.atomic
    def post(self, request, pk):

        serializer = NoticeReviewInput(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        values = serializer.validated_data

        notice = get_object_or_404(
            Notice.objects.select_for_update(),
            pk=pk,
        )

        if (
            notice.updated_at
            != values["expected_updated_at"]
        ):

            raise InternalNoticeConflict(
                "Notice has changed. Reload before reviewing."
            )

        try:

            notice = review_notice(
                notice_id=notice.pk,
                reviewer=request.user,
                new_status=values["new_status"],
                comments=values["comments"],
            )

        except NoticeReviewConflict as exc:

            raise InternalNoticeConflict(
                str(exc)
            ) from exc

        except ValueError as exc:

            raise serializers.ValidationError(
                str(exc)
            ) from exc

        return Response({
            "id": notice.pk,
            "status": notice.status,
            "reviewed_by_id": notice.reviewed_by_id,
            "reviewed_at": notice.reviewed_at,
            "updated_at": notice.updated_at,
        })
