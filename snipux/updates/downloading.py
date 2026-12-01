"""Downloading one file of a release, and nothing that is not that file."""

from __future__ import annotations

import enum
import pathlib
import shutil
import tempfile
import threading
from typing import Callable

from PyQt6.QtCore import QObject, pyqtSignal

from .. import log
from .request import network_errors, open_url, why

# How long nothing at all may arrive, not how long the whole of it may take:
# this is tens of megabytes over whatever connection the user has.
_STALLED_SECONDS = 60.0
_CHUNK_BYTES = 64 * 1024

# Told the bytes received and how many there are in all -- 0 when the server
# did not say -- and answers whether to carry on.
Progress = Callable[[int, int], bool]

# Each download gets a folder of its own under the temp directory, named
# with this and a random suffix (`tempfile.mkdtemp`, readable by this user
# only). It used to be `%TEMP%\snipux-setup-X.exe`: a name anyone could
# predict and put a file at first.
_DOWNLOAD_DIR_PREFIX = "snipux-update-"
_LEGACY_DOWNLOAD_GLOBS = ("snipux-setup-*.exe", "snipux-setup-*.exe.part")


class DownloadResult(enum.Enum):
    """How a download ended."""

    WRITTEN = "written"
    FAILED = "failed"           # the network, or the disk
    MISMATCHED = "mismatched"   # arrived, and is not the published file
    CANCELLED = "cancelled"


class _Cancelled(Exception):
    pass


def download(url: str, destination: pathlib.Path,
             opener: Callable[[str], bytes] | None = None,
             *, sha256: str | None = None,
             progress: Progress = lambda received, total: True,
             failed: Callable[[str], None] = lambda why: None) -> DownloadResult:
    """Fetch `url` into `destination`, and say whether it arrived.

    Written to a `.part` beside the target and renamed only once the whole
    body is there, so a download cut halfway through cannot leave something
    that looks like an installer and is not one.

    `sha256` is what the body must hash to (lowercase hex, from
    `Release.sha256`). A body that does not is never written anywhere.

    `failed` is told why, in a sentence for the user, when it is `FAILED`.
    """
    part = destination.with_suffix(destination.suffix + ".part")
    try:
        body = opener(url) if opener is not None else _read_url(url, progress)
        if sha256 is not None and not _is_published(body, sha256):
            return DownloadResult.MISMATCHED
        part.parent.mkdir(parents=True, exist_ok=True)
        part.write_bytes(body)
        part.replace(destination)
    except _Cancelled:
        return DownloadResult.CANCELLED
    except network_errors() as exc:
        log.note(f"Note: could not download the update: {exc}")
        part.unlink(missing_ok=True)
        failed(why(exc))
        return DownloadResult.FAILED
    return DownloadResult.WRITTEN


def _is_published(body: bytes, sha256: str) -> bool:
    import hashlib
    import hmac

    actual = hashlib.sha256(body).hexdigest()
    if hmac.compare_digest(actual, sha256):
        return True
    log.note(
        "Note: the downloaded update is not the file the release "
        f"published (SHA-256 {actual}, expected {sha256}). It was "
        "not saved and will not be run."
    )
    return False


def new_download_dir(temp_dir: pathlib.Path | None = None) -> pathlib.Path:
    """A fresh folder for one download, private to this user."""
    return pathlib.Path(tempfile.mkdtemp(prefix=_DOWNLOAD_DIR_PREFIX, dir=temp_dir))


def remove_old_downloads(temp_dir: pathlib.Path | None = None) -> None:
    """Delete what earlier updates downloaded: nothing else ever did, so
    every update left its installer -- tens of megabytes -- in the temp
    directory for good. Includes the fixed-name files from before
    downloads had folders of their own.
    """
    root = pathlib.Path(temp_dir) if temp_dir is not None else pathlib.Path(tempfile.gettempdir())
    try:
        leftovers = [
            path for path in root.glob(_DOWNLOAD_DIR_PREFIX + "*") if path.is_dir()
        ]
        for pattern in _LEGACY_DOWNLOAD_GLOBS:
            leftovers.extend(path for path in root.glob(pattern) if path.is_file())
    except OSError as exc:
        log.note(f"Note: could not look for old update downloads in {root}: {exc}")
        return
    for path in leftovers:
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        except OSError:
            # Still in use: the installer that has just restarted snipux is
            # usually this very file, not yet exited. The next launch or
            # the next update removes it.
            continue


def _read_url(url: str, progress: Progress) -> bytes:
    with open_url(url, _STALLED_SECONDS) as response:
        return _read_all(response, progress)


def _read_all(response, progress: Progress) -> bytes:
    length = response.headers.get("Content-Length") or ""
    total = int(length) if length.isdecimal() else 0
    body = bytearray()
    while chunk := response.read(_CHUNK_BYTES):
        body += chunk
        if not progress(len(body), total):
            raise _Cancelled
    # Read in pieces, a body cut short just ends.
    if len(body) < total:
        raise OSError(f"only {len(body)} of {total} bytes arrived")
    return bytes(body)


class Download(QObject):
    """One download, off the calling thread, reporting the file it wrote.

    The same shape as `UpdateCheck` and for the same reason: the tray menu
    it was started from must not sit frozen for the length of it.

    `progressed` carries the bytes received and the bytes there are, 0 when
    that is not known. `finished` carries the path on success and None on
    any failure; `result` then says which failure it was.
    """

    progressed = pyqtSignal(int, int)
    finished = pyqtSignal(object)

    def __init__(self, url: str, destination: pathlib.Path,
                 opener: Callable[[str], bytes] | None = None, parent=None,
                 *, sha256: str | None = None):
        super().__init__(parent)
        self._url = url
        self._destination = destination
        self._opener = opener
        self._sha256 = sha256
        self._cancelled = threading.Event()
        # Set before `finished` is emitted, read after it arrives.
        self.result: DownloadResult | None = None
        self.failure = ""

    def start(self) -> None:
        thread = threading.Thread(target=self._run, name="snipux-update-download")
        # Daemon, like the check's: quitting must not wait on a transfer
        # that a dead network will never finish -- and quitting is exactly
        # what happens at the end of an update.
        thread.daemon = True
        thread.start()

    def cancel(self) -> None:
        """Stops with the next piece to arrive, and writes nothing."""
        self._cancelled.set()

    def _run(self) -> None:
        self.result = download(
            self._url, self._destination, self._opener,
            sha256=self._sha256, progress=self._on_piece, failed=self._on_failed,
        )
        written = self.result is DownloadResult.WRITTEN
        self.finished.emit(str(self._destination) if written else None)

    def _on_failed(self, why: str) -> None:
        self.failure = why

    def _on_piece(self, received: int, total: int) -> bool:
        self.progressed.emit(received, total)
        return not self._cancelled.is_set()
