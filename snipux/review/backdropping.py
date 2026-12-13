"""The window's half of the backdrop: its button in the footer, the pop-up,
and keeping that to one at a time with the tools' own."""

from __future__ import annotations

from PySide6.QtCore import QEvent

from ..pro import gate, is_unlocked
from ..pro.badges import attach_badge
from .backing import Backing


class Backdropping:
    """Mixed into `ReviewWindow` ahead of its tools."""

    def _build_backing(self) -> None:
        self.backing = Backing(self._canvas, self)
        self.backing.anchor = self.footer_bar.backdrop_caret
        self.backing.changed.connect(self._on_edited)
        self.backing.panelMoved.connect(self._place_overlays)
        self.footer_bar.backdrop_button.clicked.connect(self._toggle_backing)
        self.footer_bar.backdrop_caret.clicked.connect(self._toggle_backing_panel)
        attach_badge(self.footer_bar.backdrop, "backdrop")

    def start_as_capture(self) -> None:
        """This picture was just taken: it starts on the backdrop, where the
        user asked for that. Not while it is locked: the card is for a
        click, never for a capture."""
        if not is_unlocked("backdrop"):
            return
        self.backing.start_as_capture()
        self._show_backdrop()
        self._show_size()

    def _show_backdrop(self) -> None:
        backdrop = self._canvas.backdrop
        self.footer_bar.show_backdrop(None if backdrop is None else backdrop.ground)

    def _toggle_backing(self) -> None:
        if not self.backing.is_on and not gate.allow("backdrop", self):
            return
        self._settle()
        self.backing.toggle()

    def _toggle_backing_panel(self) -> None:
        if not gate.allow("backdrop", self):
            return
        self._settle()
        self._close_bar_menus()
        self.backing.toggle_panel()

    def _make_way_for_crop(self) -> None:
        super()._make_way_for_crop()
        self.backing.close()

    def _on_tool_requested(self, tool: str, by_click: bool) -> None:
        # One pop-up at a time.
        self.backing.close()
        super()._on_tool_requested(tool, by_click)

    def _toggle_more(self) -> None:
        self.backing.close()
        super()._toggle_more()

    def eventFilter(self, watched, event) -> bool:
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and watched is getattr(self, "_canvas", None)
            and hasattr(self, "backing")
        ):
            self.backing.close()
        return super().eventFilter(watched, event)
