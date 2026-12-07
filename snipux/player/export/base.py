"""What every exporter is: a file written under another name until it is
whole, and three signals about it."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ... import log
from ...i18n import tr


def part_path(destination: Path) -> Path:
    """Where an export is written until it is whole. Beside the real name,
    so the rename is instant, and keeping its suffix last, which is where
    ffmpeg and Qt both read the container from."""
    return destination.with_name(f"{destination.stem}.part{destination.suffix}")


def free_path(candidate: Path) -> Path:
    """`candidate`, or "name 2", "name 3"... when it is taken."""
    stem, index = candidate.stem, 2
    while candidate.exists():
        candidate = candidate.with_name(f"{stem} {index}{candidate.suffix}")
        index += 1
    return candidate


class Export(QObject):
    """One file being written. A subclass writes it to `_part` and calls
    `_announce` or `_fail`, and says in `_shut_down` how to stop."""

    progressed = Signal(float)          # 0..1
    finished = Signal(str)              # written path
    failed = Signal(str)

    def __init__(self, destination: Path, parent: QObject | None = None):
        super().__init__(parent)
        self._destination = destination
        self._part = part_path(destination)
        self._done = False              # reported, or cancelled

    def start(self) -> None:
        raise NotImplementedError

    def cancel(self) -> None:
        """Stop writing and leave nothing behind. Emits nothing: whoever
        cancelled knows."""
        if self._done:
            return
        self._done = True
        self._shut_down()

    def _shut_down(self) -> None:
        self._remove_unfinished()

    def _unfinished(self) -> set[Path]:
        """Every file there may be that is no use without the rest."""
        return {self._part}

    def _remove_unfinished(self) -> None:
        for path in self._unfinished():
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                log.note(f"Note: {path} could not be deleted: {exc}")

    def _fail(self, reason: str) -> None:
        # Not only while frames are arriving: a disk that fills as the file
        # is being closed is an export that failed, and said it had worked.
        if self._done:
            return
        self._done = True
        self._shut_down()
        self.failed.emit(reason)

    def _announce(self, part: Path) -> None:
        """`part` is whole: put it in place, and say so."""
        try:
            # The suffix is what was written's: the recorder is free to
            # correct it to match the container it chose.
            written = free_path(self._destination.with_suffix(part.suffix))
            os.replace(part, written)
        except OSError as exc:
            self._fail(tr("could not write {name}: {error}", name=self._destination.name, error=exc))
            return
        self._done = True
        self._remove_unfinished()
        self.progressed.emit(1.0)
        self.finished.emit(str(written))
