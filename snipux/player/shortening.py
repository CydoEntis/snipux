"""Shorten…: the ways to make a clip shorter without losing what happens in
it, and how much faster a stretch already chosen goes."""

from __future__ import annotations

from PySide6.QtCore import QObject

from .menus import PlayerMenus
from .silence import NO_SOUND, CuttingSilence
from .speed import TIMES
from .timeline import TimelinePanel
from .trimming import Trimming
from ..i18n import tr


class Shortening(QObject):
    """The Shorten… button's menu, and the one over a stretch's label on the
    rail. What either does is `trimming`'s or `silence`'s."""

    def __init__(
        self,
        trimming: Trimming,
        silence: CuttingSilence,
        menus: PlayerMenus,
        panel: TimelinePanel,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._trimming = trimming
        self._silence = silence
        self._menus = menus
        self._panel = panel
        panel.shorten_button.clicked.connect(self.shorten)
        panel.rail.stretch_clicked.connect(self.choose_speed)

    def shorten(self) -> None:
        """Finish a stretch that was started, or offer what there is."""
        if self._trimming.is_speeding():
            self._trimming.mark_faster()
            return
        # Greyed, saying why, rather than left out: see `FlowMenu`.
        no_sound = "" if self._silence.has_sound() else NO_SOUND
        rows = [
            ("faster", tr("Faster from here"), tr("Then again where it ends"), "F", ""),
            ("silence", tr("Cut silence"), tr("Every pause over 1.5 seconds, as cuts"), "",
             no_sound),
        ]
        self._menus.open_over(self._panel.shorten_button, rows, "", 298, self._do)

    def _do(self, what: str) -> None:
        {"faster": self._trimming.mark_faster, "silence": self._silence.run}[what]()

    def choose_speed(self, index: int) -> None:
        """How many times faster stretch `index` goes, from a menu over its
        label: or that it goes at its own speed again."""
        rail = self._panel.rail
        stretch = rail.state.stretches[index]
        rows = [(str(times), tr("{times}× faster", times=times), "", "", "") for times in TIMES]
        rows.append(("1", tr("Normal speed"), "", "", ""))
        self._menus.open_over(
            rail, rows, str(stretch.times), 150,
            lambda times: self._trimming.change_faster(index, int(times)),
            rect=rail.stretches.label_rect(stretch).toAlignedRect(),
        )
