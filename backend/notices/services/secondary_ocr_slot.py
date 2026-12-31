"""Single-host, nonblocking guard for the explicitly enabled web OCR pilot."""

from contextlib import contextmanager
import errno
import math
import os
from pathlib import Path
import stat
import time


COOLDOWN_SECONDS = 10


class OCRPreviewBusy(RuntimeError):
    pass


class OCRPreviewUnavailable(RuntimeError):
    pass


@contextmanager
def preview_slot(lab_dir):
    """Allow at most one web preview per lab, with a post-run cooldown.

    The local Linux lab directory must be shared by all Django workers on
    this host. A distributed deployment needs a different coordinator.
    """
    try:
        import fcntl
    except ImportError:
        raise OCRPreviewUnavailable("Web OCR requires a supported Linux host.") from None

    root = Path(lab_dir).resolve()
    if not root.is_dir():
        raise OCRPreviewUnavailable("OCR lab is unavailable.")
    path = root / ".web-preview.lock"
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW
    try:
        fd = os.open(path, flags, 0o600)
    except OSError:
        raise OCRPreviewUnavailable("OCR preview lock is unavailable.") from None

    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
        ):
            raise OCRPreviewUnavailable("OCR preview lock has unsafe permissions.")

        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise OCRPreviewBusy("An OCR preview is already running.") from None
            raise OCRPreviewUnavailable("OCR preview lock is unavailable.") from None

        # The timestamp is read and updated only while holding the lock.
        try:
            data = os.read(fd, 128).decode("ascii").strip()
            last = float(data) if data else 0.0
            if not math.isfinite(last) or last < 0:
                raise ValueError
        except (OSError, ValueError, UnicodeError):
            raise OCRPreviewUnavailable("OCR preview lock is invalid.") from None
        if last and time.time() - last < COOLDOWN_SECONDS:
            raise OCRPreviewBusy("Please wait before running another OCR preview.")

        try:
            yield
        finally:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                os.ftruncate(fd, 0)
                os.write(fd, str(time.time()).encode("ascii"))
            except OSError:
                raise OCRPreviewUnavailable("Unable to update OCR preview cooldown.") from None
    finally:
        # Closing the descriptor releases the flock even after worker errors.
        os.close(fd)
