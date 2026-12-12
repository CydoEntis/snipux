"""The rail's own menus: other ways to finish, and everything behind "…".
A family's tools are in the drawer under it (`annotaterail.drawer`)."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel

from snipux.i18n import tr
from snipux.rail import Menu, style


_FINISH_W = 220


class FinishMenu(Menu):
    """Copy, Save, Edit and Pin. A pick runs, and is the default from then
    on (not Pin, which is a window of its own)."""

    picked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent, min_width=_FINISH_W)
        self.rows = {}

    def prepare(self, primary: str, pin_unavailable: str) -> None:
        """`primary` is what Enter does; `pin_unavailable` is why Pin cannot
        work here, or ""."""
        self.clear()
        self.rows = {}
        for destination, label, icon, key in (
            ("Copy", tr("Copy"), "copy", "Ctrl C"),
            ("Save", tr("Save"), "save", "Ctrl S"),
            ("Open", tr("Edit"), "edit", "E"),
            ("Pin", tr("Pin"), "pin", ""),
        ):
            if destination == primary:
                label, key = tr("{action} (default)", action=label), "Enter"
            row = self.add_row(label, icon=icon, key=key)
            row.clicked.connect(lambda _=False, d=destination: self.picked.emit(d))
            self.rows[destination] = row
        if pin_unavailable:
            self.rows["Pin"].setEnabled(False)
            self.add(_note(pin_unavailable, self))
        self.fit()


def _note(text: str, parent) -> QLabel:
    note = QLabel(text, parent)
    note.setWordWrap(True)
    note.setFont(style.font(11, 400))
    note.setStyleSheet(f"color: {style.colour('muted').name()}; padding: 0 10px 4px 10px;")
    # A wrapping label asks for one line until it knows its width.
    width = _FINISH_W - 2 * style.Metric.MENU_PAD
    note.setFixedWidth(width)
    note.setFixedHeight(note.heightForWidth(width))
    return note


class MoreMenu(Menu):
    """What a snip needs now and then: hiding or clearing the marks, Hide
    sensitive and the watermark."""

    hideMarksRequested = Signal()
    clearRequested = Signal()
    hideSensitiveToggled = Signal(bool)
    watermarkToggled = Signal()
    watermarkOptionsRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, min_width=_FINISH_W)
        self.hide_row = self.add_row(tr("Hide marks"), icon="hide", key="Ctrl H")
        self.hide_row.clicked.connect(self.hideMarksRequested)
        self.clear_row = self.add_row(
            tr("Clear all marks"), icon="trash", key="Ctrl ⌫", danger=True
        )
        self.clear_row.clicked.connect(self.clearRequested)
        self.sensitive_row = self.add_row(tr("Hide sensitive info"), icon="shield")
        self.sensitive_row.clicked.connect(self._toggle_sensitive)
        self.watermark_row = self.add_row(tr("Watermark"), icon="watermark")
        self.watermark_row.clicked.connect(self.watermarkToggled)
        self.options_row = self.add_row(tr("Watermark position…"), icon="corner")
        self.options_row.clicked.connect(self.watermarkOptionsRequested)
        self._sensitive_on = False

    def prepare(self, extras, has_marks: bool, marks_hidden: bool) -> None:
        """`extras` is the rail's `Extras`."""
        self.hide_row.set_content(
            tr("Show marks") if marks_hidden else tr("Hide marks"),
            "show" if marks_hidden else "hide",
        )
        self.hide_row.setEnabled(has_marks)
        self.clear_row.setEnabled(has_marks)
        self._sensitive_on = extras.hide_sensitive
        _show_switch(
            self.sensitive_row, extras.hide_sensitive, extras.hide_sensitive_unavailable
        )
        _show_switch(self.watermark_row, extras.watermark, extras.watermark_unavailable)
        self.options_row.setEnabled(not extras.watermark_unavailable)
        self.fit()

    def _toggle_sensitive(self) -> None:
        self.hideSensitiveToggled.emit(not self._sensitive_on)


def _show_switch(row, on: bool, unavailable: str) -> None:
    row.set_key(tr("On") if on else "")
    row.setEnabled(not unavailable)
    row.setToolTip(unavailable)
