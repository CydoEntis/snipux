"""What reaches past Snipux's own windows: seeing input in other programs, and
keeping a pin or the result card on top of them. X11 allows both to anyone; on Wayland it takes
the compositor: Hyprland's is asked for both, KWin's only to place a window."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect

from snipux import capture, log
from snipux.i18n import tr

from . import input_watch, session
from ..base.inputwatch import InputWatch
from .hyprland import cards, ctl, pins
from .hyprland.input_watch import HyprlandInputWatch
from .kde import placing


class OverOtherPrograms:
    """Part of `LinuxPlatform`, which keeps `_maximised`."""

    def watch_input(self) -> InputWatch | None:
        if self.input_watch_unavailable_reason():
            return None
        try:
            if session.on_hyprland_wayland():
                return HyprlandInputWatch()
            return input_watch.X11InputWatch()
        except OSError as problem:
            log.note(f"Note: clicks cannot be seen: {problem}")
            return None

    def input_watch_unavailable_reason(self) -> str:
        if session.on_x11() or session.on_hyprland_wayland():
            return ""
        return tr("Wayland does not let a program see clicks in others")

    def pointer_position(self) -> QPoint:
        if session.on_hyprland_wayland():
            at = ctl.query("cursorpos")
            if isinstance(at, dict) and "x" in at and "y" in at:
                return QPoint(int(at["x"]), int(at["y"]))
        return super().pointer_position()

    def can_pin(self) -> bool:
        """A pin has to be placed where it was cut and stay on top. A Wayland
        client can ask for neither itself."""
        return (
            capture.detect_session_type() == "x11"
            or session.on_hyprland_wayland()
            or session.on_kde_wayland()
        )

    def pin_unavailable_reason(self) -> str:
        if self.can_pin():
            return ""
        return tr("Wayland doesn't let an app place its own window or keep it on top.")

    def show_pin(self, widget, rect: QRect) -> None:
        if session.on_kde_wayland():
            placing.show_placed(widget, rect)
            return
        if not session.on_hyprland_wayland():
            widget.show()
            return
        placed = pins.prepare(widget, rect, self._maximised.keep)
        widget.show()
        if placed:
            pins.strip_title_bar(widget)
        else:
            log.note("Note: Hyprland could not be asked to place the pin")

    def shows_result_card(self) -> bool:
        return session.on_x11() or session.on_hyprland_wayland() or session.on_kde_wayland()

    def show_result_card(self, widget, rect: QRect) -> bool:
        if session.on_kde_wayland():
            placing.show_placed(widget, rect)
            return True
        if not session.on_hyprland_wayland():
            return super().show_result_card(widget, rect)
        if not cards.prepare(widget, rect, self._maximised.keep):
            log.note("Note: Hyprland could not be asked to place the result card")
            return False
        widget.show()
        pins.strip_title_bar(widget)
        return True
