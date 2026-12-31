"""Read-only, bounded preview of an isolated EasyOCR process.

This service deliberately does not create or update notices, entities,
associations, matches, alerts, or delivery records.
"""

import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

import pymupdf


MAX_IMAGE_SIDE = 4000
MAX_REGIONS = 2000
MAX_REGION_TEXT = 4096
MAX_STDOUT = 8 * 1024 * 1024
OCR_TIMEOUT = 180

LABEL_PATTERN = re.compile(
    r"khata|khatha|katha|survey|\bsy\.?\s*no|\bpid\b|"
    r"site\s*(?:no|number)|plot\s*(?:no|number)|"
    r"ಖಾತ|ಸರ್ವ|ಪಿಐಡಿ|ಪಿ\.?\s*ಐ\.?\s*ಡಿ|ನಿವೇಶನ|ಸೈಟ್",
    re.IGNORECASE,
)


class SecondaryOCRPreviewError(RuntimeError):
    """The preview could not be completed safely."""


def resolve_source_pdf(media_root, file_path):
    if not file_path:
        raise SecondaryOCRPreviewError("Notice source PDF is unavailable.")
    root = Path(media_root).resolve()
    path = (root / file_path).resolve()
    if (
        not path.is_relative_to(root)
        or path.suffix.lower() != ".pdf"
        or not path.is_file()
    ):
        raise SecondaryOCRPreviewError("Notice source PDF is unavailable.")
    return path


def normalized_box(value):
    try:
        box = tuple(float(value[key]) for key in ("x0", "y0", "x1", "y1"))
    except (KeyError, TypeError, ValueError, OverflowError):
        raise SecondaryOCRPreviewError("Invalid notice bounding box.") from None
    x0, y0, x1, y1 = box
    if not (
        all(math.isfinite(item) for item in box)
        and 0 <= x0 < x1 <= 1
        and 0 <= y0 < y1 <= 1
    ):
        raise SecondaryOCRPreviewError("Invalid notice bounding box.")
    return box


def render_notice_image(pdf_path, page_number, bbox, destination, dpi=600):
    if not isinstance(dpi, int) or not 200 <= dpi <= 600:
        raise SecondaryOCRPreviewError("DPI must be between 200 and 600.")
    x0, y0, x1, y1 = normalized_box(bbox)
    try:
        with pymupdf.open(pdf_path) as pdf:
            if not pdf.is_pdf or pdf.needs_pass:
                raise SecondaryOCRPreviewError("Source PDF cannot be rendered.")
            if not isinstance(page_number, int) or not 1 <= page_number <= len(pdf):
                raise SecondaryOCRPreviewError("Invalid source page number.")
            page = pdf[page_number - 1]
            if page.rotation:
                raise SecondaryOCRPreviewError(
                    "Rotated PDF pages are not supported by this preview."
                )
            rect = page.rect
            clip = pymupdf.Rect(
                rect.x0 + x0 * rect.width,
                rect.y0 + y0 * rect.height,
                rect.x0 + x1 * rect.width,
                rect.y0 + y1 * rect.height,
            )
            if clip.is_empty or clip.is_infinite:
                raise SecondaryOCRPreviewError("Invalid PDF crop.")
            scale = min(dpi / 72, (MAX_IMAGE_SIDE - 2) / max(clip.width, clip.height))
            pix = page.get_pixmap(
                matrix=pymupdf.Matrix(scale, scale),
                clip=clip,
                colorspace=pymupdf.csRGB,
                alpha=False,
            )
            if not (
                0 < pix.width <= MAX_IMAGE_SIDE
                and 0 < pix.height <= MAX_IMAGE_SIDE
            ):
                raise SecondaryOCRPreviewError("Invalid rendered image dimensions.")
            pix.save(destination)
            return {"width": pix.width, "height": pix.height, "requested_dpi": dpi}
    except SecondaryOCRPreviewError:
        raise
    except Exception as exc:
        raise SecondaryOCRPreviewError("Unable to render the source PDF.") from exc


def validate_worker_result(payload):
    if not isinstance(payload, dict) or payload.get("engine") != "easyocr":
        raise SecondaryOCRPreviewError("Invalid secondary OCR response.")
    regions = payload.get("regions")
    if not isinstance(regions, list) or len(regions) > MAX_REGIONS:
        raise SecondaryOCRPreviewError("Invalid secondary OCR regions.")
    for index, region in enumerate(regions):
        if not isinstance(region, dict):
            raise SecondaryOCRPreviewError("Invalid secondary OCR region.")
        text = region.get("text")
        confidence = region.get("confidence")
        bbox = region.get("bbox")
        if not isinstance(text, str) or len(text) > MAX_REGION_TEXT:
            raise SecondaryOCRPreviewError("Invalid secondary OCR text.")
        if not (
            isinstance(confidence, (int, float))
            and not isinstance(confidence, bool)
            and math.isfinite(confidence)
            and 0 <= confidence <= 1
        ):
            raise SecondaryOCRPreviewError("Invalid secondary OCR confidence.")
        if not (
            isinstance(bbox, list)
            and len(bbox) == 4
            and all(
                isinstance(point, list)
                and len(point) == 2
                and all(
                    isinstance(coord, (int, float))
                    and not isinstance(coord, bool)
                    and math.isfinite(coord)
                    for coord in point
                )
                for point in bbox
            )
        ):
            raise SecondaryOCRPreviewError("Invalid secondary OCR bounding box.")
        region["index"] = index
    elapsed = payload.get("recognition_seconds")
    if not (
        isinstance(elapsed, (int, float))
        and not isinstance(elapsed, bool)
        and math.isfinite(elapsed)
        and elapsed >= 0
    ):
        raise SecondaryOCRPreviewError("Invalid secondary OCR duration.")
    return {"engine": "easyocr", "regions": regions, "recognition_seconds": elapsed}


def run_worker(image, python_executable, model_dir, *, timeout=OCR_TIMEOUT):
    if not isinstance(timeout, int) or not 1 <= timeout <= OCR_TIMEOUT:
        raise SecondaryOCRPreviewError("Invalid OCR preview timeout.")
    # Do not resolve the interpreter symlink: that would escape the lab venv.
    python_path = Path(python_executable).expanduser().absolute()
    model_path = Path(model_dir).expanduser().resolve()
    if not python_path.is_file() or not os.access(python_path, os.X_OK):
        raise SecondaryOCRPreviewError("OCR lab Python executable is unavailable.")
    if not model_path.is_dir():
        raise SecondaryOCRPreviewError("OCR lab model directory is unavailable.")

    worker = Path(__file__).with_name("easyocr_preview_worker.py")
    env = {
        key: os.environ[key]
        for key in ("HOME", "PATH", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR")
        if key in os.environ
    }
    env["PYTHONIOENCODING"] = "utf-8"
    command = [
        str(python_path),
        str(worker),
        "--image", str(image),
        "--model-dir", str(model_path),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            timeout=timeout,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise SecondaryOCRPreviewError("Secondary OCR timed out.") from None
    except OSError as exc:
        raise SecondaryOCRPreviewError("Unable to start the OCR lab worker.") from exc
    if completed.returncode != 0:
        raise SecondaryOCRPreviewError(
            f"OCR lab worker failed (exit {completed.returncode}). "
            "Check the lab installation and local models."
        )
    if len(completed.stdout) > MAX_STDOUT:
        raise SecondaryOCRPreviewError("Secondary OCR response is too large.")
    try:
        payload = json.loads(completed.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SecondaryOCRPreviewError("Invalid secondary OCR response.") from None
    return validate_worker_result(payload)


def relevant_regions(regions):
    """Show nearby evidence only; do not infer or merge property identifiers."""
    selected = set()
    for position, region in enumerate(regions):
        if LABEL_PATTERN.search(region["text"]):
            selected.update(range(max(0, position - 1), min(len(regions), position + 4)))
    return [regions[position] for position in sorted(selected)]


def preview_notice_page(
    *, notice_page, media_root, python_executable, model_dir, dpi=600, include_all=False,
    timeout=OCR_TIMEOUT,
):
    if (
        notice_page.coordinate_format != "XYXY"
        or notice_page.coordinate_unit != "NORMALIZED"
    ):
        raise SecondaryOCRPreviewError("Normalized XYXY notice coordinates are required.")

    document_page = notice_page.document_page
    path = resolve_source_pdf(media_root, document_page.document.file_path)
    with tempfile.TemporaryDirectory(prefix="estateguard-ocr-preview-") as folder:
        image = Path(folder) / "notice.png"
        dimensions = render_notice_image(
            path, document_page.page_number, notice_page.bounding_box, image, dpi
        )
        result = run_worker(image, python_executable, model_dir, timeout=timeout)

    regions = result["regions"]
    return {
        "read_only": True,
        "notice_id": notice_page.notice_id,
        "notice_page_id": notice_page.pk,
        "source_page": document_page.page_number,
        "image": dimensions,
        "engine": result["engine"],
        "recognition_seconds": result["recognition_seconds"],
        "total_regions": len(regions),
        "regions": regions if include_all else relevant_regions(regions),
        "human_review_required": True,
        "verified": False,
        "automatic_alert_allowed": False,
    }
