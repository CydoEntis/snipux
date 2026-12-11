"""Copying the words out of a box dragged anywhere on the screen."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from PySide6.QtGui import QImage

from snipux import log, output, platform, sensitive
from snipux.app.notices import Notices
from snipux.app.tools.screen import ToolScreen
from snipux.i18n import tr
from snipux.worker import Worker

if TYPE_CHECKING:
    from snipux.frozen import FrozenDesk

_ASK = tr("Drag a box round some words, or a QR code, to copy what it says  ·  Esc")
_READING = tr("Reading…")
_NOTHING = tr("No words found there. Try a bigger box  ·  Esc")
# How much of what was copied is said.
_SAID = 60


class TextCopy:
    def __init__(self, screen: ToolScreen, notices: Notices):
        self._screen = screen
        self._notices = notices
        self._worker: Worker | None = None

    def start(self) -> None:
        from snipux import copytext

        desk = self._screen.open(copytext.TextWindow)
        if desk is None:
            return
        desk.say(_ASK if platform.current.recognizes_text() else _only_codes())
        for window in desk.windows:
            window.picked.connect(self._read)

    def _read(self, image: QImage) -> None:
        from snipux import copytext

        if self._worker is not None:
            return
        # The screen stays up till then: on Wayland, a window that has closed
        # can no longer put anything on the clipboard.
        self._screen.desk.say(_READING)
        reads = platform.current.recognizes_text()
        recognize = platform.current.recognize_text if reads else None
        self._worker = Worker("snipux-copy-text")
        self._worker.run(
            partial(copytext.read, image, recognize),
            partial(self._on_read, self._screen.desk),
        )

    def _on_read(
        self, desk: FrozenDesk, text: str | None, error: Exception | None
    ) -> None:
        self._worker.stop()
        self._worker = None
        if self._screen.desk is not desk:
            # Esc, while it was being read.
            return
        if text:
            output.copy_text_to_clipboard(text)
            self._screen.close()
            self._notices.confirm(tr("Copied: {text}", text=_shortened(text)))
        else:
            desk.say(_why_not(error))


def _why_not(error: Exception | None) -> str:
    if isinstance(error, sensitive.RecognitionFailed):
        return tr("That could not be read: {error}", error=error)
    if error is not None:
        log.note(f"Note: copying text stopped unexpectedly: {error!r}")
        return tr("That could not be read.")
    return _NOTHING if platform.current.recognizes_text() else _only_codes()


def _only_codes() -> str:
    reason = platform.current.text_recognition_unavailable_reason()
    return tr("Only QR codes can be read. {reason}  ·  Esc", reason=reason)


def _shortened(text: str) -> str:
    said = " ".join(text.split())
    return said if len(said) <= _SAID else said[: _SAID - 1].rstrip() + "…"
