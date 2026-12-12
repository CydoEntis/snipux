"""What the overlay says over the frame that is not the bar: the toast, the
hint HUD and the close button."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRectF

from snipux import design
from snipux.overlay.part import OverlayPart
from snipux.overlay.toast import OverlayToast
from snipux.overlaychrome import AskedHUD, HintHUD, CloseButton

# How far the close button is from its monitor's corner.
CLOSE_BUTTON_MARGIN = 16
# Between the top bar and the hints under it.
HUD_GAP = 8


class Notices(OverlayPart):
    def __init__(self, window, hints_enabled: bool, asked_for: str = ""):
        """`asked_for` is what an AI tool asked the user to show it, which
        then has the hints' place, shown from the start."""
        super().__init__(window)
        self.toast = OverlayToast(window)
        self.toast.actionClicked.connect(self._on_toast_action)
        # What the toast's action does; None while it has none.
        self._undo: Callable[[], None] | None = None
        self.hints_enabled = hints_enabled or bool(asked_for)
        self.hud = AskedHUD(asked_for, window) if asked_for else HintHUD(window)
        self.hud.hide()
        # Escape's visible counterpart: it discards any ink and closes in
        # one click. Only where neither the top bar nor a rail is up to
        # offer the same.
        self.close_button = CloseButton(window)
        self.close_button.clicked.connect(window.cancel)
        self.close_button.hide()

    def place(self) -> None:
        self.place_hud()
        self.place_close_button()

    def place_hud(self) -> None:
        """Along the top, or under the top bar while that is up."""
        chooser = self.window.chooser
        shown = chooser.row
        # Only a bar along the top: it moves to the bottom out of a
        # selection's way.
        along_top = not shown.isHidden() and shown.y() < self.window.placement.bounds().center().y()
        top = shown.geometry().bottom() + HUD_GAP if along_top else 0
        self.hud.setGeometry(0, top, self.window.width(), design.tokens.Metric.HUD_H)

    def show(self) -> None:
        self.sync_hud()
        self.place_close_button()

    def hide(self) -> None:
        self.toast.hide()
        self.hud.hide()
        self.close_button.hide()

    def place_close_button(self) -> None:
        """In the top-right corner of the monitor the capture is on, or
        away. The corner of the window is the corner of the whole virtual
        desktop, which with a rightmost monitor mounted lower is in a gap
        nothing shows.
        """
        self.place_hud()
        # `placement.bounds` already stops short of whatever the desktop
        # reserves along the monitor's top and right edges.
        bounds = self.window.placement.bounds()
        self.close_button.move(
            round(bounds.right() - CLOSE_BUTTON_MARGIN - CloseButton._SIZE),
            round(bounds.top() + CLOSE_BUTTON_MARGIN),
        )
        self.close_button.setVisible(self._is_the_only_way_out())

    def _is_the_only_way_out(self) -> bool:
        window = self.window
        return (
            window.isVisible()
            and window.session.active
            and window.chooser.row.isHidden()
            and window.bar.isHidden()
            # The record rail has its own.
            and not window.recording.armed
        )

    def say(
        self, icon_name: str, text: str,
        *, action: str = "", on_action: Callable[[], None] | None = None,
    ) -> None:
        """A toast, held back while the window is not on screen.

        A child's own `show()` is enough to paint it into a `grab()` of a window
        that was never shown, which every gate on `isVisible()` here is for.
        """
        window = self.window
        if not window.isVisible():
            return
        self._undo = on_action
        selected = window.selection.rect
        self.toast.show_message(
            icon_name, text, window.placement.bounds(),
            selection=None if selected is None else QRectF(selected), action=action,
        )

    def _on_toast_action(self) -> None:
        if self._undo is not None:
            self._undo()

    def set_hints_enabled(self, enabled: bool) -> None:
        self.hints_enabled = enabled
        self.sync_hud()

    def sync_hud(self) -> None:
        if self.hints_enabled and self.window.isVisible():
            self.place_hud()
            self.hud.show()
            self.hud.raise_()
        else:
            self.hud.hide()
