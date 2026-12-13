"""Which recorder Windows will record with, said in Settings once the probe
(`recording/windows/fast/probe.py`) has answered -- watched for, never
waited on, so the page opens at once."""

from __future__ import annotations

from PySide6.QtCore import QTimer

from ....i18n import tr
from ... import kit

_WATCH_MS = 250

CHECKING, FAST, NO_FFMPEG, NO_ENCODER = "checking", "fast", "no-ffmpeg", "no-encoder"


def state_of(found) -> tuple[str, str]:
    """(state, the card's maker) for the probe's answer, None while it has
    none."""
    if found is None:
        return CHECKING, ""
    if found.usable:
        return FAST, found.encoders[0].vendor
    return (NO_FFMPEG if found.binary is None else NO_ENCODER), ""


def recorder_words(state: str, vendor: str) -> str:
    if state == FAST:
        return tr("Fast recorder: {card} graphics card", card=vendor)
    if state == NO_FFMPEG:
        return tr("Standard recorder — install ffmpeg for smoother 60 fps recordings")
    if state == NO_ENCODER:
        return tr("Standard recorder — ffmpeg found no graphics card encoder that works here")
    return tr("Finding out which recorder to use…")


def frame_rate_words(state: str) -> str:
    """What is added under the frame rate, where it will not be honoured."""
    if state == NO_FFMPEG:
        return tr("Without ffmpeg, Windows records about 30 frames a second.")
    if state == NO_ENCODER:
        return tr("The standard recorder takes about 30 frames a second.")
    return ""


class RecorderRow:
    """The row, and `then(state)` told once the answer is in."""

    def __init__(self, probe, then):
        self._probe = probe
        self._then = then
        probe.start()
        state, vendor = state_of(probe.result())
        self.row = kit.SettingRow(tr("Recorder"), recorder_words(state, vendor))
        self._timer = QTimer(self.row)
        self._timer.setInterval(_WATCH_MS)
        self._timer.timeout.connect(self._check)
        if state == CHECKING:
            self._timer.start()

    def _check(self) -> None:
        state, vendor = state_of(self._probe.result())
        if state == CHECKING:
            return
        self._timer.stop()
        self.row.set_description(recorder_words(state, vendor))
        self._then(state)
