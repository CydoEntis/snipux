"""The panel: the two lists, and closing itself."""

from __future__ import annotations

from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QRect, Qt, pyqtSignal
from PyQt6.QtGui import QCursor, QGuiApplication, QKeyEvent
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import design, output
from ..design import tokens
from ..winchrome import _ui_font, scrollbar_style
from .card import Card, copied_card, saved_card
from .metrics import CARD_GAP, EDGE_GAP, PAD, PANEL_W


class HistoryPanel(QWidget):
    """The panel itself. `show_beside_tray()` places and shows it; it closes
    on Escape, its close button, or when another window takes focus."""

    copy_requested = pyqtSignal(object)     # an output.CopiedItem, or a saved Path
    open_requested = pyqtSignal(object)     # a saved Path

    TABS = ("Copied", "Saved")

    def __init__(self, copied: list[output.CopiedItem], saved: list[Path]):
        super().__init__(None, Qt.WindowType.Tool
                         | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("Snipux history")
        self.setFixedWidth(PANEL_W)
        self.setObjectName("panel")
        self.setStyleSheet(
            f"QWidget#panel {{ background: {tokens.Win.WINDOW_BG};"
            f" border: 1px solid {tokens.Win.BORDER}; }}" + scrollbar_style()
        )
        self._copied = copied
        self._saved = saved
        # Only close on losing focus once the panel has actually had it:
        # the deactivation that comes before the first activation is the
        # tray's own, not the user leaving.
        self._was_active = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(PAD, PAD, PAD, PAD)
        layout.setSpacing(12)
        layout.addLayout(self._build_header())
        layout.addLayout(self._build_tabs())
        layout.addWidget(self._build_scroll(), 1)
        self.cards: list[Card] = []
        self.show_tab(self.TABS[0])

    # -- construction -----------------------------------------------------

    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        title = QLabel("History")
        title.setFont(_ui_font(14.0, 600))
        title.setStyleSheet(f"color: {tokens.Win.TEXT_PRIMARY};")
        header.addWidget(title, 1)
        self.close_button = _close_button()
        self.close_button.clicked.connect(self.close)
        header.addWidget(self.close_button)
        return header

    def _build_tabs(self) -> QHBoxLayout:
        tabs = QHBoxLayout()
        tabs.setSpacing(4)
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self._tab_group.buttonClicked.connect(self._on_tab_clicked)
        self.tab_buttons: dict[str, QPushButton] = {}
        for name in self.TABS:
            button = _tab_button(name)
            self._tab_group.addButton(button)
            self.tab_buttons[name] = button
            tabs.addWidget(button)
        return tabs

    def _build_scroll(self) -> QScrollArea:
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; }")
        return self._scroll

    # -- the lists ----------------------------------------------------------

    def refresh(self, copied: list[output.CopiedItem], saved: list[Path]) -> None:
        self._copied = copied
        self._saved = saved
        self.show_tab(self.current_tab)

    def _on_tab_clicked(self, button: QPushButton) -> None:
        self.show_tab(button.text())

    def show_tab(self, name: str) -> None:
        self.current_tab = name
        self.tab_buttons[name].setChecked(True)
        self.cards = (
            [copied_card(item) for item in self._copied] if name == "Copied"
            else [saved_card(path) for path in self._saved]
        )
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(CARD_GAP)
        for card in self.cards:
            card.clicked.connect(self._on_card_clicked)
            card.open_clicked.connect(self._on_card_open)
            column.addWidget(card)
        if not self.cards:
            column.addWidget(_empty_note(name))
        column.addStretch(1)
        self._put_in(body)

    def _put_in(self, body: QWidget) -> None:
        # `setWidget` deletes the list it replaces on the spot, and what
        # replaces it is usually a click still being handled by one of that
        # list's own cards.
        replaced = self._scroll.takeWidget()
        self._scroll.setWidget(body)
        if replaced is not None:
            replaced.deleteLater()

    # `sender()`, because a lambda holding this panel, kept by a card in it,
    # is a cycle Python cannot see into.

    def _on_card_clicked(self) -> None:
        self.copy_requested.emit(self.sender().entry)

    def _on_card_open(self) -> None:
        self.open_requested.emit(self.sender().entry)

    def is_gone(self) -> bool:
        """Whether Qt has deleted it. For whoever keeps the panel to ask when
        `destroyed` says one went, which need not be the one it still has.

        Asked from a bound method, never known from a lambda holding the
        panel: when both are garbage together Python clears the lambda's
        variables first, `destroyed` then calls it, and that is fatal.
        """
        return sip.isdeleted(self)

    # -- on screen ----------------------------------------------------------

    def show_beside_tray(self) -> None:
        """Down the right of the screen the pointer is on (where the tray
        was just clicked), inside the work area so the taskbar stays clear.
        Logical, virtual-desktop coordinates throughout: `availableGeometry`
        and `setGeometry` are both in that space."""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.setGeometry(QRect(
                area.right() + 1 - PANEL_W - EDGE_GAP,
                area.top() + EDGE_GAP,
                PANEL_W,
                area.height() - 2 * EDGE_GAP,
            ))
        self.show()
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event) -> None:
        if event.type() == event.Type.ActivationChange:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active:
                self.close()
        super().changeEvent(event)


def _close_button() -> QPushButton:
    win, metric = tokens.Win, tokens.WinMetric
    button = QPushButton()
    button.setIcon(design.icon("close", win.ICON_IDLE))
    button.setFixedSize(metric.TITLEBAR_BTN, metric.TITLEBAR_BTN)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip("Close")
    button.setAccessibleName("Close")
    button.setStyleSheet(
        f"QPushButton {{ background: transparent; border: none;"
        f" border-radius: {metric.TITLEBAR_BTN_R}px; }}"
        f"QPushButton:hover {{ background: {win.CONTROL_BG_HOVER}; }}"
        f"QPushButton:focus {{ border: 1px solid {win.ICON_IDLE}; }}"
    )
    return button


def _tab_button(name: str) -> QPushButton:
    win = tokens.Win
    button = QPushButton(name)
    button.setCheckable(True)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFont(_ui_font(12.5, 500))
    button.setFixedHeight(30)
    button.setStyleSheet(
        f"QPushButton {{ background: {win.CHROME_BG}; color: {win.TEXT_MUTED};"
        f" border: 1px solid {win.SEGMENT_BORDER}; border-radius: 8px; }}"
        f"QPushButton:hover {{ color: {win.TEXT_SECONDARY}; }}"
        f"QPushButton:focus {{ border-color: {win.ICON_IDLE}; }}"
        f"QPushButton:checked {{ background: {win.SELECTED_BG};"
        f" color: {win.TEXT_PRIMARY}; }}"
    )
    return button


def _empty_note(tab: str) -> QLabel:
    note = QLabel(
        "Nothing copied yet. What you copy with Snipux shows up "
        "here until Snipux quits."
        if tab == "Copied" else "Nothing saved yet."
    )
    note.setWordWrap(True)
    note.setFont(_ui_font(12.5, 400))
    note.setStyleSheet(f"color: {tokens.Win.TEXT_NOTE};")
    return note
