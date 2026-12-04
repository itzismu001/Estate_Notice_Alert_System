import logging

from notices.models import NoticePage

from notices.services.notice_crop_service import (
    generate_notice_crop,
    resolve_media_path,
)


logger = logging.getLogger(__name__)


def generate_saved_notice_crop(notice_page_id):

    try:

        notice_page = (
            NoticePage.objects.select_related(
                "document_page__document"
            ).get(pk=notice_page_id)
        )

        if notice_page.crop_image_path:

            existing = resolve_media_path(
                notice_page.crop_image_path
            )

            if existing.is_file():
                return True

        generate_notice_crop(notice_page)

        logger.info(
            "Crop generated for notice page %s",
            notice_page_id,
        )

        return True

    except Exception:

        logger.exception(
            "Crop generation failed for notice page %s",
            notice_page_id,
        )

        return False
