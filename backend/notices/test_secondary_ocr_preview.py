"""Unit tests for the isolated, read-only secondary OCR preview."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import pymupdf

from notices.services import easyocr_preview_worker as worker
from notices.services import secondary_ocr_preview as preview


BOX = {"x0": 0.1, "y0": 0.2, "x1": 0.4, "y1": 0.7}


def response(text="69ACC", confidence=0.661):
    return {
        "engine": "easyocr",
        "recognition_seconds": 6.08,
        "regions": [{
            "text": text,
            "confidence": confidence,
            "bbox": [[0, 0], [10, 0], [10, 5], [0, 5]],
        }],
    }


class SecondaryOCRPreviewTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.pdf_path = self.root / "source.pdf"
        with pymupdf.open() as pdf:
            page = pdf.new_page(width=1000, height=1000)
            page.insert_text((180, 280), "Khata No. 69ACC")
            pdf.save(self.pdf_path)

    def test_reject_outside_media_root(self):
        with tempfile.TemporaryDirectory() as other:
            outside = Path(other) / "private.pdf"
            outside.touch()
            with self.assertRaises(preview.SecondaryOCRPreviewError):
                preview.resolve_source_pdf(self.root, outside)

    def test_resolve_relative_source_path(self):
        self.assertEqual(
            preview.resolve_source_pdf(self.root, "source.pdf"), self.pdf_path
        )

    def test_reject_invalid_coordinates(self):
        for bbox in ({}, {"x0": 0.7, "y0": 0, "x1": 0.1, "y1": 1},
                     {**BOX, "x0": float("nan")}):
            with self.subTest(bbox=bbox), self.assertRaises(preview.SecondaryOCRPreviewError):
                preview.normalized_box(bbox)

    def test_render_is_bounded(self):
        image = self.root / "crop.png"
        size = preview.render_notice_image(self.pdf_path, 1, BOX, image)
        self.assertTrue(image.is_file())
        self.assertLessEqual(max(size["width"], size["height"]), 4000)
        self.assertGreater(size["height"], size["width"])

    def test_reject_unsupported_or_missing_page(self):
        with self.assertRaises(preview.SecondaryOCRPreviewError):
            preview.render_notice_image(self.pdf_path, 2, BOX, self.root / "crop.png")
        with self.assertRaises(preview.SecondaryOCRPreviewError):
            preview.render_notice_image(self.pdf_path, 1, BOX, self.root / "crop.png", dpi=1000)

    def test_invalid_response_is_rejected(self):
        for value in (float("nan"), 1.5, -0.1, True, "0.9"):
            with self.subTest(value=value), self.assertRaises(preview.SecondaryOCRPreviewError):
                preview.validate_worker_result(response(confidence=value))

    def test_relevant_regions_keep_original_text(self):
        regions = [{"text": text} for text in (
            "Unrelated", "ಖಾತಲ", "ಸಂಖ್ಯೆ:", "69ACC   PID N", "272//70033", "Unrelated ending"
        )]
        result = preview.relevant_regions(regions)
        self.assertIn(regions[3], result)
        self.assertIn(regions[4], result)

    def test_worker_uses_isolated_environment_and_timeout(self):
        complete = subprocess.CompletedProcess([], 0, json.dumps(response()).encode(), b"")
        with patch.object(preview.subprocess, "run", return_value=complete) as run:
            with patch.dict(preview.os.environ, {"DJANGO_SECRET_KEY": "example", "PYTHONPATH": "/app"}):
                result = preview.run_worker(self.root / "crop.png", sys.executable, self.root)
        self.assertEqual(result["regions"][0]["text"], "69ACC")
        self.assertEqual(run.call_args.kwargs["timeout"], 180)
        self.assertNotIn("DJANGO_SECRET_KEY", run.call_args.kwargs["env"])
        self.assertNotIn("PYTHONPATH", run.call_args.kwargs["env"])

    def test_worker_timeout_is_fail_closed(self):
        with patch.object(preview.subprocess, "run", side_effect=subprocess.TimeoutExpired([], 180)):
            with self.assertRaisesRegex(preview.SecondaryOCRPreviewError, "timed out"):
                preview.run_worker(self.root / "crop.png", sys.executable, self.root)

    def test_preview_never_verifies_and_removes_temporary_image(self):
        record = SimpleNamespace(
            notice_id=57, pk=57, coordinate_format="XYXY",
            coordinate_unit="NORMALIZED", bounding_box=BOX,
            document_page=SimpleNamespace(
                page_number=1, document=SimpleNamespace(file_path="source.pdf")
            )
        )
        captured = []
        def fake_run(image, python_executable, model_dir, *, timeout):
            self.assertTrue(image.is_file())
            captured.append(image)
            return preview.validate_worker_result(response("Khata 69ACC"))
        with patch.object(preview, "run_worker", side_effect=fake_run):
            result = preview.preview_notice_page(
                notice_page=record, media_root=self.root,
                python_executable=sys.executable, model_dir=self.root
            )
        self.assertTrue(result["read_only"])
        self.assertTrue(result["human_review_required"])
        self.assertFalse(result["verified"])
        self.assertFalse(result["automatic_alert_allowed"])
        self.assertFalse(captured[0].exists())

    def test_worker_does_not_download_models(self):
        reader = Mock()
        reader.readtext.return_value = [
            ([[0, 0], [10, 0], [10, 5], [0, 5]], "69ACC", 0.661)
        ]
        constructor = Mock(return_value=reader)
        fake_module = SimpleNamespace(Reader=constructor)
        with patch.dict(sys.modules, {"easyocr": fake_module}):
            result = worker.run("notice.png", "models")
        constructor.assert_called_once_with(
            ["kn", "en"], gpu=False, model_storage_directory="models", download_enabled=False
        )
        self.assertEqual(result["regions"][0]["text"], "69ACC")
        self.assertAlmostEqual(result["regions"][0]["confidence"], 0.661)
