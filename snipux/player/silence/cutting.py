"""Cut silence: every long quiet stretch of the recording, as ordinary cuts."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ..edit import Edit
from ..playback import Playback
from ..trimsteps import TrimHistory
from .finding import Loudness, silences
from .levels import LoudnessProbe
from ...i18n import ntr, tr
from ...pro import gate

NO_SOUND = tr("This recording has no sound")


class CuttingSilence(QObject):
    """The command, the decode it starts, and the cuts that come of it.

    What is found is cut the way X cuts, so each silence is hatched on the
    rail, can be dragged or put back with its ×, and all of them come back
    with one Ctrl+Z. The levels are kept for the file they were read from:
    asked again, after a silence was put back, the answer is instant.
    """

    changed = Signal()
    said = Signal(str)
    refused = Signal(str)

    def __init__(
        self,
        edit: Edit,
        playback: Playback,
        history: TrimHistory,
        parent: QObject | None = None,
        *,
        probe=LoudnessProbe,
    ):
        super().__init__(parent)
        self._edit = edit
        self._playback = playback
        self._history = history
        self._make_probe = probe
        self._probe: LoudnessProbe | None = None
        self._heard: tuple[Path, Loudness] | None = None

    def has_sound(self) -> bool:
        return self._edit.path is not None and self._playback.has_sound()

    def run(self) -> None:
        if not gate.allow("cut_silence"):
            return
        path = self._edit.path
        if not self.has_sound():
            self.refused.emit(NO_SOUND)
        elif self._heard is not None and self._heard[0] == path:
            self._cut(self._heard[1])
        elif self._probe is None or self._probe.path != path:
            self._listen(path)

    def _listen(self, path: Path) -> None:
        self.forget()
        self._probe = self._make_probe(path, self)
        self._probe.ready.connect(self._on_heard)
        self._probe.failed.connect(self._on_failed)
        self.said.emit(tr("Listening for silence…"))
        self._probe.start()

    def forget(self) -> None:
        """Stop listening: another recording is open."""
        if self._probe is not None:
            self._probe.blockSignals(True)
            self._probe.stop()
            self._probe.deleteLater()
            self._probe = None

    def _on_heard(self, loudness: Loudness) -> None:
        path = self._probe.path
        self.forget()
        self._heard = (path, loudness)
        if path == self._edit.path:
            self._cut(loudness)

    def _on_failed(self, why: str) -> None:
        self.forget()
        self.refused.emit(tr("Could not listen for silence: {why}", why=why))

    def _cut(self, loudness: Loudness) -> None:
        if not loudness.has_sound:
            self.refused.emit(NO_SOUND)
            return
        if loudness.is_silent_throughout:
            self.refused.emit(tr("It is silent all the way through"))
            return
        trim = self._edit.trim
        within = [
            (max(start, trim.start), min(end, trim.end))
            for start, end in silences(loudness, trim.duration)
        ]
        self._apply([(start, end) for start, end in within if end - start > 0.05])

    def _apply(self, found: list[tuple[float, float]]) -> None:
        """All of `found` as one step, or none of it."""
        trim = self._edit.trim
        before, kept_before = list(trim.cuts), trim.kept
        count, kept = 0, kept_before
        with self._history.step():
            for start, end in found:
                if not trim.cut_out(start, end):
                    trim.cuts = before
                    self.refused.emit(tr("That would leave nothing of the recording"))
                    return
                # One already inside a cut is not another silence cut.
                if trim.kept < kept - 0.01:
                    count, kept = count + 1, trim.kept
        if not count:
            self.said.emit(tr("No silence found"))
            return
        self.changed.emit()
        self.said.emit(_cut_words(count, kept_before - trim.kept))


def _cut_words(count: int, seconds: float) -> str:
    """As in "Cut 4 silences (12 s)": of what was kept, not of the silences,
    some of which may have been cut already."""
    return ntr(
        "Cut {n} silence ({seconds} s)", "Cut {n} silences ({seconds} s)", count,
        seconds=round(seconds),
    )
