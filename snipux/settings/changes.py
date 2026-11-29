"""What has been changed on this visit to Settings, and writing it."""

from __future__ import annotations

from typing import Iterable

from .pane import Pane


class Changes:
    """`dirty` is whether there is anything to lose by closing."""

    def __init__(self, panes: Iterable[Pane]):
        self.dirty = False
        self._panes = list(panes)
        # What every control said when it was last known to match the disk,
        # so Save can write what changed and leave the rest alone. Read off
        # the controls rather than the config: a control may not be able to
        # show what is stored (the GIF card, with no ffmpeg), and that is
        # not an edit.
        self._stored: dict = {}
        for pane in self._panes:
            self._stored.update(pane.values())

    def write(self) -> list[str]:
        """Write what was changed on this visit, and only that: Settings can
        sit open for hours, and the chooser, the overlay and the editor
        write some of the same keys meanwhile. Returns what could not be
        written, each problem once.
        """
        problems = []
        for pane in self._panes:
            problems += self._write_values(pane)
        problems += [pane.write_files() for pane in self._panes]
        return list(dict.fromkeys(filter(None, problems)))

    def _write_values(self, pane: Pane) -> list[str]:
        problems = []
        for name, value in pane.values().items():
            before = self._stored[name]
            if value == before:
                continue
            problem = pane.write(name, value, before)
            if not problem:
                self._stored[name] = value
            problems.append(problem)
        return problems
