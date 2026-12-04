import os
import tempfile
from pathlib import Path

import pymupdf

from django.conf import settings

from notices.models import NoticePage

from documents.services.database_saver import (
    validate_normalized_bbox,
)


def resolve_media_path(relative_path):

    root = Path(settings.MEDIA_ROOT).resolve()

    path = (root / relative_path).resolve()

    if not path.is_relative_to(root):
        raise ValueError("Invalid media storage path.")

    return path


def generate_notice_crop(notice_page):

    if (
        notice_page.coordinate_format
        != NoticePage.CoordinateFormat.XYXY
        or notice_page.coordinate_unit
        != NoticePage.CoordinateUnit.NORMALIZED
    ):
        raise ValueError(
            "Unsupported bounding-box coordinates."
        )

    document_page = notice_page.document_page
    document = document_page.document

    bbox = validate_normalized_bbox(
        notice_page.bounding_box
    )

    pdf_path = resolve_media_path(
        document.file_path
    )

    if not pdf_path.is_file():
        raise FileNotFoundError(
            "Original newspaper PDF is missing."
        )

    relative_path = (
        Path("notice_crops")
        / f"document_{document.id}"
        / f"page_{document_page.page_number}"
        / f"notice_page_{notice_page.id}.png"
    )

    output_path = resolve_media_path(
        relative_path
    )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with pymupdf.open(pdf_path) as pdf:

        page_index = document_page.page_number - 1

        if not 0 <= page_index < pdf.page_count:
            raise ValueError("Invalid PDF page number.")

        page = pdf[page_index]

        if page.rotation != 0:
            raise ValueError(
                "Rotated page requires coordinate validation."
            )

        rect = page.rect

        crop = pymupdf.Rect(
            rect.x0 + bbox["x0"] * rect.width,
            rect.y0 + bbox["y0"] * rect.height,
            rect.x0 + bbox["x1"] * rect.width,
            rect.y0 + bbox["y1"] * rect.height,
        )

        crop = crop & rect

        if crop.is_empty or crop.is_infinite:
            raise ValueError("Invalid crop region.")

        scale = min(
            3.0,
            4000 / max(crop.width, crop.height),
        )

        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(scale, scale),
            clip=crop,
            colorspace=pymupdf.csRGB,
            alpha=False,
        )

        image_bytes = pixmap.tobytes("png")

    temporary_path = None

    try:

        with tempfile.NamedTemporaryFile(
            dir=output_path.parent,
            suffix=".png",
            delete=False,
        ) as temporary:

            temporary_path = Path(temporary.name)
            temporary.write(image_bytes)

        os.replace(
            temporary_path,
            output_path,
        )

    finally:

        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    NoticePage.objects.filter(
        pk=notice_page.pk
    ).update(
        crop_image_path=relative_path.as_posix()
    )

    notice_page.crop_image_path = (
        relative_path.as_posix()
    )

    return output_path
