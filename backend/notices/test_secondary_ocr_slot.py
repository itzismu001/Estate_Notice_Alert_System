"""Tests for the single-host web OCR guard."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from notices.services.secondary_ocr_slot import (
    OCRPreviewBusy, OCRPreviewUnavailable, preview_slot,
)


@unittest.skipUnless(os.name == "posix", "Web OCR pilot requires POSIX file locks")
class SecondaryOCRSlotTests(unittest.TestCase):
    def test_concurrent_request_is_rejected(self):
        with tempfile.TemporaryDirectory() as lab:
            with preview_slot(lab):
                with self.assertRaises(OCRPreviewBusy):
                    with preview_slot(lab):
                        self.fail("Concurrent OCR was admitted")

    def test_completed_request_sets_cooldown(self):
        with tempfile.TemporaryDirectory() as lab:
            with patch("notices.services.secondary_ocr_slot.time.time", return_value=1000):
                with preview_slot(lab):
                    pass
                with self.assertRaises(OCRPreviewBusy):
                    with preview_slot(lab):
                        self.fail("Cooldown was ignored")
            with patch("notices.services.secondary_ocr_slot.time.time", return_value=1011):
                with preview_slot(lab):
                    pass

    def test_failure_releases_lock_and_still_sets_cooldown(self):
        with tempfile.TemporaryDirectory() as lab:
            with patch("notices.services.secondary_ocr_slot.time.time", return_value=1000):
                with self.assertRaisesRegex(ValueError, "worker failure"):
                    with preview_slot(lab):
                        raise ValueError("worker failure")
                with self.assertRaises(OCRPreviewBusy):
                    with preview_slot(lab):
                        pass
            with patch("notices.services.secondary_ocr_slot.time.time", return_value=1011):
                with preview_slot(lab):
                    pass

    def test_symlink_and_invalid_timestamp_fail_closed(self):
        with tempfile.TemporaryDirectory() as lab:
            path = Path(lab) / ".web-preview.lock"
            target = Path(lab) / "original"
            target.write_text("unmodified")
            path.symlink_to(target)
            with self.assertRaises(OCRPreviewUnavailable):
                with preview_slot(lab):
                    pass
            self.assertEqual(target.read_text(), "unmodified")
            path.unlink()
            path.write_text("invalid")
            path.chmod(0o600)
            with self.assertRaises(OCRPreviewUnavailable):
                with preview_slot(lab):
                    pass
