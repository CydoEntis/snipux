"""More…: what there is to do that has no button of its own."""

from __future__ import annotations

from PySide6.QtCore import QObject

from .closeups.adding import AddingCloseUps
from .hiding import HidingSensitive
from .menus import PlayerMenus
from .silence import NO_SOUND, CuttingSilence
from .timeline import TimelinePanel
from .trimming import Trimming
from ..i18n import tr
from ..pro import badge_text


class Shortening(QObject):
    """The More… button's menu. What each row does is somebody else's."""

    def __init__(
        self,
        trimming: Trimming,
        silence: CuttingSilence,
        menus: PlayerMenus,
        panel: TimelinePanel,
        close_ups: AddingCloseUps,
        hiding: HidingSensitive,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._trimming = trimming
        self._silence = silence
        self._menus = menus
        self._panel = panel
        self._close_ups = close_ups
        self._hiding = hiding
        panel.shorten_button.clicked.connect(self.shorten)

    def shorten(self) -> None:
        """Finish a stretch that was started, or offer what there is."""
        if self._trimming.is_speeding():
            self._trimming.mark_faster()
            return
        self._menus.open_over(self._panel.shorten_button, self.rows(), "", 298, self.do)

    def rows(self) -> list[tuple[str, str, str, str, str]]:
        # Greyed, saying why, rather than left out: see `FlowMenu`.
        no_sound = "" if self._silence.has_sound() else NO_SOUND
        rows = [
            ("in", tr("Start here"), "", "I", ""),
            ("out", tr("End here"), "", "O", ""),
            ("cut", tr("Cut from here"), tr("Then again where it ends"), "X", ""),
            ("faster", tr("Faster from here"), tr("Then again where it ends"),
             badge_text("speed_up") or "F", ""),
            ("silence", tr("Cut silence"), tr("Every pause over 1.5 seconds, as cuts"),
             badge_text("cut_silence"), no_sound),
            ("hide", tr("Hide sensitive"),
             tr("Black out passwords and keys on screen"),
             badge_text("hide_sensitive_recordings"), self._hiding.unavailable_reason()),
        ]
        # Only for a recording some are known of.
        return rows + (self._menus.clicks_rows() if self._close_ups.taps else [])

    def do(self, what: str) -> None:
        commands = {
            "in": self._trimming.mark_in,
            "out": self._trimming.mark_out,
            "cut": self._trimming.mark_cut,
            "faster": self._trimming.mark_faster,
            "silence": self._silence.run,
            "hide": self._hiding.toggle,
        }
        if what in commands:
            commands[what]()
        else:
            self._menus.do_with_clicks(what)
