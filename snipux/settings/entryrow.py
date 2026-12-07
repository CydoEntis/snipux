"""One row of an `EntryList`."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import design
from ..design import tokens
from ..i18n import tr
from ..winchrome import mono_font
from .entrytext import EntryText, RowEditor
from .style import rgba
from .text import note_label


class EntryRow(QWidget):
    """One entry in an `EntryList`: its text, which becomes a field when
    clicked, its remove control, and room beneath for why it is wrong.

    The row judges nothing. It reports an edit or a removal and the list
    decides, because only the list can see whether new text duplicates
    another row.
    """

    edit_committed = Signal(str)
    remove_requested = Signal()

    def __init__(self, entry: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._entry = entry
        self._editing = False
        self._problem = ""

        self._text = EntryText(entry)
        self._editor = self._build_editor()
        self._remove = self._build_remove()
        self._frame = self._build_frame()
        self._name_for(entry)
        self._reason = self._build_reason()

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(tokens.WinMetric.ENTRY_REASON_GAP)
        column.addWidget(self._frame)
        column.addWidget(self._reason)
        self._refresh()

    def _build_frame(self) -> QFrame:
        metric = tokens.WinMetric
        # Named so its stylesheet can say `#entryRow`: QLabel is a QFrame
        # too, and an unqualified QFrame rule would draw a second border
        # around the text inside it.
        frame = QFrame()
        frame.setObjectName("entryRow")
        frame.setFixedHeight(metric.ENTRY_ROW_H)
        frame.setCursor(Qt.CursorShape.IBeamCursor)
        # A plain frame is not sent hover events unless it asks, and without
        # them its stylesheet's :hover never applies.
        frame.setAttribute(Qt.WidgetAttribute.WA_Hover)
        frame.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        frame.setAccessibleDescription(tr("Enter to edit, Delete to remove"))
        line = QHBoxLayout(frame)
        line.setContentsMargins(metric.ENTRY_TEXT_INSET, 0, metric.ENTRY_REMOVE_INSET, 0)
        line.setSpacing(metric.ENTRY_GAP)
        line.addWidget(self._text, 1)
        line.addWidget(self._editor, 1)
        line.addWidget(self._remove)
        return frame

    def _build_editor(self) -> RowEditor:
        editor = RowEditor()
        editor.setAccessibleName(tr("Entry"))
        editor.setFont(mono_font(12))
        editor.setStyleSheet(
            "QLineEdit { background: transparent; border: none; padding: 0;"
            f" color: {tokens.Win.TEXT_PRIMARY}; }}"
        )
        editor.committed.connect(lambda: self._finish(commit=True))
        editor.abandoned.connect(lambda: self._finish(commit=False))
        editor.hide()
        return editor

    def _build_remove(self) -> QPushButton:
        win, metric = tokens.Win, tokens.WinMetric
        button = QPushButton()
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(tr("Remove"))
        button.setIcon(design.icon("close", win.ICON_IDLE))
        button.setIconSize(QSize(metric.ENTRY_REMOVE_ICON, metric.ENTRY_REMOVE_ICON))
        button.setFixedSize(metric.ENTRY_REMOVE, metric.ENTRY_REMOVE)
        button.setStyleSheet(
            "QPushButton { background: transparent; border: none;"
            f" border-radius: {metric.ENTRY_REMOVE_RADIUS}px; }}"
            f"QPushButton:hover {{ background: {win.CONTROL_BG_HOVER}; }}"
            f"QPushButton:focus {{ border: 1px solid {win.ICON_IDLE}; }}"
        )
        button.clicked.connect(self.remove_requested)
        return button

    @staticmethod
    def _build_reason() -> QLabel:
        reason = note_label("", tokens.Win.ERR_FG)
        reason.setTextFormat(Qt.TextFormat.PlainText)
        reason.hide()
        return reason

    def entry(self) -> str:
        return self._entry

    def _name_for(self, entry: str) -> None:
        self._frame.setAccessibleName(entry)
        self._remove.setAccessibleName(tr("Remove {entry}", entry=entry))

    def set_entry(self, entry: str) -> None:
        self._entry = entry
        self._name_for(entry)
        self._text.set_full_text(entry)

    def is_editing(self) -> bool:
        return self._editing

    def set_problem(self, reason: str | None) -> None:
        self._problem = reason or ""
        self._reason.setText(self._problem)
        self._reason.setVisible(bool(self._problem))
        self._refresh()

    def begin_edit(self) -> None:
        if self._editing:
            return
        self._editing = True
        self._editor.setText(self._entry)
        self._editor.selectAll()
        self._text.hide()
        self._editor.show()
        self._editor.setFocus(Qt.FocusReason.MouseFocusReason)
        self._refresh()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        # The frame's, passed up: the editor keeps its own.
        if self._frame.hasFocus():
            if event.key() in (
                Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space, Qt.Key.Key_F2,
            ):
                self.begin_edit()
                event.accept()
                return
            if event.key() == Qt.Key.Key_Delete:
                event.accept()
                self.remove_requested.emit()
                return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.begin_edit()
            event.accept()
            return
        super().mousePressEvent(event)

    def _finish(self, commit: bool) -> None:
        if not self._editing:
            return
        # Cleared before the editor is hidden: hiding a focused field moves
        # focus away from it, and the focus-out that follows must find the
        # edit already over rather than commit it a second time -- or commit
        # one that Escape just abandoned.
        self._editing = False
        text = self._editor.text()
        if self._editor.hasFocus():
            # Enter or Escape, not focus moving elsewhere: the row keeps the
            # keyboard rather than it jumping to whatever comes next.
            self._frame.setFocus(Qt.FocusReason.OtherFocusReason)
        self._editor.hide()
        self._text.show()
        self._refresh()
        if commit:
            self.edit_committed.emit(text)

    def _refresh(self) -> None:
        win, metric = tokens.Win, tokens.WinMetric
        if self._problem:
            border, fill, colour = rgba("ERR_BORDER"), rgba("ERR_BG"), win.ERR_FG
        else:
            border, fill, colour = win.FIELD_BORDER, win.FIELD_BG, win.TEXT_PRIMARY
        if self._editing:
            border = tokens.Color.ACCENT
        hover = (
            ""
            if self._editing or self._problem
            else f"#entryRow:hover {{ border-color: {win.CONTROL_BORDER_HOVER}; }}"
            f"#entryRow:focus {{ border-color: {win.ICON_IDLE}; }}"
        )
        self._frame.setStyleSheet(
            f"#entryRow {{ background: {fill}; border: 1px solid {border};"
            f" border-radius: {metric.ENTRY_ROW_RADIUS}px; }}" + hover
        )
        self._text.setStyleSheet(f"color: {colour}; background: transparent;")
