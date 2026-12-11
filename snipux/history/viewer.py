"""One of the recents looked at: the preview over the others."""

from __future__ import annotations

from PySide6.QtCore import QPropertyAnimation, QRect, QSizeF, Qt, Signal
from PySide6.QtGui import QMouseEvent, QPainter
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QWidget,
)

from ..i18n import tr
from ..winchrome import mono_font, scrollbar_style, ui_font
from .actions import Action, actions_for
from .bigpicture import BigPicture
from .buttons import icon_button, round_button
from .catalog import Catalog
from .describing import meta_of
from .entries import Entry, is_recording, text_of
from .metrics import (
    PANEL, PREVIEW_ALPHA, PREVIEW_MAX_W, PREVIEW_MIN_W, PREVIEW_POP_MS, PREVIEW_SHARE, SCRIM,
    TEXT, TEXT_QUIET, TEXT_SOFT,
)
from .paint import faded
from .viewbuttons import preview_button

_ROW_H, _GAP, _EDGE_UP, _ARROW_IN = 44, 14, 64, 28


class Viewer(QWidget):
    """The capture as big as it fits, its name and what can be done with it
    underneath, and the one before and after it at either side."""

    acted = Signal(object, object)      # an Action, an Entry
    stepped = Signal(int)
    closed = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.entry: Entry | None = None
        self.buttons: dict[Action, QPushButton] = {}
        self.body: QWidget | None = None
        self.before_button = self._step_button("left", tr("Previous"), -1)
        self.after_button = self._step_button("right", tr("Next"), 1)
        self.close_button = icon_button("close", tr("Close preview"), self)
        self.close_button.clicked.connect(self.closed)
        self._row = QWidget(self)
        self._title = _label(ui_font(15.0, 600), TEXT, self._row)
        self.meta = _label(mono_font(12.0), TEXT_QUIET, self._row)
        self._build_row()
        self.hide()

    def _build_row(self) -> None:
        names = QWidget(self._row)
        column = QHBoxLayout(self._row)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        self._title.setParent(names)
        self.meta.setParent(names)
        names.setMinimumWidth(120)
        names.setFixedHeight(_ROW_H)
        self._title.setGeometry(0, 2, 2000, 20)
        self.meta.setGeometry(0, 24, 2000, 18)
        self._names = names
        column.addWidget(names, 1)
        self._buttons_row = QHBoxLayout()
        self._buttons_row.setSpacing(8)
        column.addLayout(self._buttons_row)

    def _step_button(self, icon: str, name: str, by: int) -> QPushButton:
        button = round_button(icon, name, self)
        button.setProperty("by", by)
        button.clicked.connect(self._on_step)
        return button

    # -- what is shown -----------------------------------------------------

    def look_at(
        self, entry: Entry, catalog: Catalog, *, before: bool, after: bool, can_float: bool
    ) -> None:
        fresh = self.isHidden()
        # Read again only where it can look different: a poster may have landed.
        if entry != self.entry or is_recording(entry):
            self._show_body(_body_for(entry, catalog.duration_of(entry), self))
        self.entry = entry
        self._title.setText(catalog.title_of(entry))
        self.meta.setText(meta_of(entry, catalog))
        self.before_button.setEnabled(before)
        self.after_button.setEnabled(after)
        self._show_buttons(actions_for(entry, can_float=can_float), catalog.is_pinned(entry))
        self.show()
        self.raise_()
        self._place()
        if fresh:
            self._pop_in()

    def _show_body(self, body: QWidget) -> None:
        if self.body is not None:
            self.body.hide()
            self.body.deleteLater()
        self.body = body
        if isinstance(body, BigPicture):
            body.play_clicked.connect(self._on_play)
        body.show()

    def _show_buttons(self, actions: list[Action], pinned: bool) -> None:
        for button in self.buttons.values():
            self._buttons_row.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons = {}
        for action in actions:
            button = preview_button(action, pinned, self._row)
            button.setProperty("action", action)
            button.clicked.connect(self._on_button)
            self._buttons_row.addWidget(button)
            button.show()
            self.buttons[action] = button

    # -- where it all goes ---------------------------------------------------

    def _column_width(self) -> int:
        wide = min(PREVIEW_MAX_W, round(self.width() * PREVIEW_SHARE))
        return max(wide, min(PREVIEW_MIN_W, self.width() - 2 * _GAP))

    def _place(self) -> None:
        self.close_button.move(self.width() - 20 - self.close_button.width(), 20)
        middle = self.height() // 2 - self.before_button.height() // 2
        self.before_button.move(_ARROW_IN, middle)
        self.after_button.move(self.width() - _ARROW_IN - self.after_button.width(), middle)
        if self.body is None:
            return
        wide = self._column_width()
        picture = wide - 2 * (_ARROW_IN + self.before_button.width())
        picture = min(wide, max(picture, min(wide, PREVIEW_MIN_W)))
        room = QSizeF(picture, max(120, self.height() - 2 * _EDGE_UP - _ROW_H - _GAP))
        tall = room.height()
        if isinstance(self.body, BigPicture):
            tall = max(120, round(self.body.fitted(room).height()))
        top = max(_GAP, (self.height() - round(tall) - _GAP - _ROW_H) // 2)
        self.body.setGeometry((self.width() - picture) // 2, top, picture, round(tall))
        self._row.setGeometry(
            QRect((self.width() - wide) // 2, top + round(tall) + _GAP, wide, _ROW_H)
        )
        self._row.layout().activate()
        self._elide()

    def _elide(self) -> None:
        metrics = self._title.fontMetrics()
        self._title.setText(
            metrics.elidedText(self._title.text(), Qt.TextElideMode.ElideRight, self._names.width())
        )

    def _pop_in(self) -> None:
        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(PREVIEW_POP_MS)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        # Taken off after: an effect left on repaints everything through it.
        fade.finished.connect(self._popped)
        fade.start()
        self._fade = fade

    def _popped(self) -> None:
        self.setGraphicsEffect(None)

    # -- events ------------------------------------------------------------

    def _on_button(self) -> None:
        self.acted.emit(self.sender().property("action"), self.entry)

    def _on_play(self) -> None:
        self.acted.emit(Action.EDIT, self.entry)

    def _on_step(self) -> None:
        self.stepped.emit(self.sender().property("by"))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), faded(SCRIM, PREVIEW_ALPHA))
        painter.end()


class _Words(QPlainTextEdit):
    def __init__(self, text: str, parent: QWidget):
        super().__init__(text, parent)
        self.setReadOnly(True)
        # The keys are the overlay's.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFont(ui_font(14.0, 400))
        self.setStyleSheet(
            f"QPlainTextEdit {{ background: {PANEL}; color: {TEXT_SOFT};"
            " border: 0; border-radius: 10px; padding: 16px; }" + scrollbar_style()
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        super().mousePressEvent(event)
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        event.accept()


def _body_for(entry: Entry, duration: str, parent: QWidget) -> QWidget:
    words = text_of(entry)
    return BigPicture(entry, duration, parent) if words is None else _Words(words, parent)


def _label(font, colour: str, parent: QWidget) -> QLabel:
    label = QLabel(parent)
    label.setFont(font)
    label.setStyleSheet(f"color: {colour}; background: transparent;")
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label
