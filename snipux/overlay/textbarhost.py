"""When the text bar is up over the overlay, and where."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRectF

from snipux.rail import motion
from snipux.shapes import Text
from snipux.textbar import TextBar, text_bar_position
from snipux.webui import paint_with_entis


class TextBarHost(QObject):
    """Up over the label being typed, or else the selected one. Built the
    first time there is one."""

    def __init__(self, window, markpick):
        super().__init__(window)
        self._markpick = markpick
        self.bar: TextBar | None = None
        # The annotate rail goes when a recording arms or the selection does,
        # and the window hides for a delay: neither says so any other way.
        self._watching = False

    def _watch(self) -> None:
        if not self._watching:
            self._watching = True
            self.parent().installEventFilter(self)
            self.parent().bar.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        kind = event.type()
        if kind == QEvent.Type.Hide and watched is self.parent():
            self.hide()
        elif kind in (QEvent.Type.Show, QEvent.Type.Hide):
            self.sync()
        return False

    def _label(self) -> QRectF | None:
        """Where the label the bar is for is, window-local."""
        if not self._markpick.is_live():
            return None
        editor = self.parent().ink.text_editor
        if editor.draft is not None:
            return QRectF(editor.field.geometry())
        mark = self._markpick.selected
        return mark.chip_rect() if isinstance(mark, Text) else None

    def sync(self) -> None:
        self._watch()
        label = self._label()
        if label is None:
            self.hide()
            return
        window = self.parent()
        bar = self._ensure_bar()
        bar.show_style(self._markpick.style())
        position, bar.tip_side = text_bar_position(
            label, QRectF(window.placement.bounds()), bar.sizeHint()
        )
        bar.move(position)
        if bar.isHidden():
            bar.show()
            bar.raise_()
            motion.appear(bar, motion.RISE)

    def hide(self) -> None:
        if self.bar is not None and not self.bar.isHidden():
            self.bar.close_menu()
            self.bar.hide()

    def _ensure_bar(self) -> TextBar:
        if self.bar is None:
            window = self.parent()
            self.bar = TextBar(window.popups, window)
            paint_with_entis(self.bar)
            self.bar.styleChanged.connect(
                lambda changes: self._markpick.set_style(**changes)
            )
        return self.bar
