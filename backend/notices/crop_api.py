from pathlib import Path

from django.conf import settings
from django.http import FileResponse
from django.shortcuts import get_object_or_404

from rest_framework.authentication import (
    SessionAuthentication,
)

from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from notices.models import NoticePage


class NoticeCropView(APIView):

    authentication_classes = [
        SessionAuthentication,
    ]

    permission_classes = [
        IsAdminUser,
    ]

    def get(self, request, page_id):

        notice_page = get_object_or_404(
            NoticePage,
            pk=page_id,
        )

        if not notice_page.crop_image_path:

            return Response(
                {"detail": "Notice image is unavailable."},
                status=404,
            )

        media_root = Path(
            settings.MEDIA_ROOT
        ).resolve()

        crop_root = (
            media_root / "notice_crops"
        ).resolve()

        image_path = (
            media_root / notice_page.crop_image_path
        ).resolve()

        if (
            not crop_root.is_relative_to(media_root)
            or not image_path.is_relative_to(crop_root)
            or image_path.suffix.lower() != ".png"
            or not image_path.is_file()
        ):

            return Response(
                {"detail": "Notice image is unavailable."},
                status=404,
            )

        response = FileResponse(
            image_path.open("rb"),
            content_type="image/png",
        )

        response["Cache-Control"] = (
            "private, no-store"
        )

        response["X-Content-Type-Options"] = (
            "nosniff"
        )

        return response
