"""Where a guide's words are written."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import QFileDialog, QLabel, QMessageBox, QScrollArea, QVBoxLayout, QWidget

from ..design import tokens
from ..i18n import ntr, tr
from ..winchrome import AccentButton, SecondaryButton, WinWindow, ui_font
from . import document
from .fields import line_field
from .steprow import StepRow
from .steps import Guide, Step

_SIZE = (860, 760)
_PAD, _GAP = 24, 14


class GuideWindow(WinWindow):
    copied = Signal(QImage)
    saved = Signal(Path)

    def __init__(self, guide: Guide, folder: Path):
        """`folder` is where saving it starts from."""
        super().__init__(tr("How-to guide"), size=_SIZE)
        self.guide = guide
        self._folder = folder
        self._is_saved = False
        self.rows: list[StepRow] = []
        self._build_body()
        self._build_buttons()
        self._show_steps()

    # -- construction ------------------------------------------------------

    def _build_body(self) -> None:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        self._column = QVBoxLayout(page)
        self._column.setContentsMargins(_PAD, _PAD, _PAD, _PAD)
        self._column.setSpacing(_GAP)
        self.title_field = line_field(tr("What this is a guide to"), 20.0)
        self.title_field.setText(self.guide.title)
        self.title_field.textEdited.connect(self._on_title)
        self._column.addWidget(self.title_field)
        self._column.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        scroll.setWidget(page)
        outer = QVBoxLayout(self.body)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def _build_buttons(self) -> None:
        self._said = QLabel()
        self._said.setFont(ui_font(12.0, 400))
        self._said.setStyleSheet(f"color: {tokens.Win.TEXT_MUTED}; background: transparent;")
        self.footer_left.addWidget(self._said)
        self.copy_button = SecondaryButton(tr("Copy as picture"))
        self.copy_button.clicked.connect(self._on_copy)
        self.save_button = AccentButton(tr("Save…"))
        self.save_button.clicked.connect(self.save)
        for button in (self.copy_button, self.save_button):
            self.footer_right.addWidget(button)
        QShortcut(QKeySequence.StandardKey.Save, self, self.save)

    # -- its steps ---------------------------------------------------------

    def _show_steps(self) -> None:
        for row in self.rows:
            row.hide()
            # Not now: one of them may be what asked for this.
            row.deleteLater()
        count = len(self.guide.steps)
        self.rows = [StepRow(step, n, count) for n, step in enumerate(self.guide.steps)]
        for place, row in enumerate(self.rows):
            row.edited.connect(self._touch)
            row.moved.connect(self._on_moved)
            row.removed.connect(self._on_removed)
            self._column.insertWidget(place + 1, row)
        self._said.setText(ntr("{n} step", "{n} steps", count))
        for button in (self.copy_button, self.save_button):
            button.setEnabled(count > 0)

    def _on_moved(self, step: Step, by: int) -> None:
        self.guide.move(step, by)
        self._touch()
        self._show_steps()

    def _on_removed(self, step: Step) -> None:
        self.guide.remove(step)
        self._touch()
        self._show_steps()

    def _on_title(self, title: str) -> None:
        self.guide.title = title
        self._touch()

    def _touch(self) -> None:
        self._is_saved = False

    # -- where it goes -----------------------------------------------------

    def _on_copy(self) -> None:
        self.copied.emit(document.as_picture(self.guide))

    def save(self) -> bool:
        if not self.guide.steps:
            return False
        name, _filter = QFileDialog.getSaveFileName(
            self, tr("Save guide"), str(self._folder / f"{self._name()}.html"), document.FILTERS
        )
        if not name:
            return False
        path = document.named(Path(name))
        try:
            document.write(self.guide, path)
        except OSError as problem:
            QMessageBox.warning(
                self, "Snipux", tr("Could not save the guide: {problem}", problem=problem)
            )
            return False
        self._is_saved = True
        self.saved.emit(path)
        return True

    def _name(self) -> str:
        kept = "".join(
            each if each.isalnum() or each in " -_" else " " for each in self.guide.title
        )
        return " ".join(kept.split()) or "guide"

    def closeEvent(self, event) -> None:
        if not self._may_close():
            event.ignore()
            return
        super().closeEvent(event)

    def _may_close(self) -> bool:
        if self._is_saved or not self.guide.steps:
            return True
        button = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self, "Snipux", tr("Save this guide before closing it?"),
            button.Save | button.Discard | button.Cancel, button.Save,
        )
        if answer == button.Save:
            return self.save()
        return answer == button.Discard
