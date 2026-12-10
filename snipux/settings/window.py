"""The Settings window.

`docs/design/handoff-windows.md` section 2 is the authority. 780 x 580, a
182px nav rail, a pane for each row of it, a 56px footer. Not a modal dialog
-- the user may well want it open while they test a snip.

Nothing applies live. Save commits the lot; the caller's `on_saved` callback
(`app`'s `_on_settings_saved`) is what actually rebinds the shortcut,
platform seam and all -- this window only decides *what* to save.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QStackedWidget,
    QWidget,
)

from ..design import tokens
from ..i18n import tr
from ..winchrome import AccentButton, SecondaryButton, WinWindow, ui_font, scrollbar_style
from .annotation import AnnotationPane
from .capture import CapturePane
from .changes import Changes
from .hide import HidePane
from .nav import NavRail
from .pane import Pane
from .saving import SavingPane
from .tray import TrayPane
from .watermark import WatermarkPane


class SettingsWindow(WinWindow):
    """Settings. `on_saved` fires once Save has committed, so the controller
    that owns the tray can rebind the shortcut without this window knowing
    what a controller is.
    """

    def __init__(
        self,
        *,
        parent: QWidget | None = None,
        config_dir: Path | None = None,
        on_saved: Callable[[], None] | None = None,
        on_report_problem: Callable[[], None] | None = None,
        on_show_tour: Callable[[], None] | None = None,
    ):
        super().__init__(
            tr("Snipux Settings"),
            size=(tokens.WinMetric.SETTINGS_W, tokens.WinMetric.SETTINGS_H),
            parent=parent,
        )
        self._on_saved = on_saved
        self._on_report_problem = on_report_problem
        self.nav = NavRail(
            can_report=on_report_problem is not None, can_tour=on_show_tour is not None
        )
        self.nav.pageChosen.connect(self._show_pane)
        self.nav.reportRequested.connect(self._report_problem)
        if on_show_tour is not None:
            self.nav.tourRequested.connect(on_show_tour)

        body = QHBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.nav)
        body.addWidget(self._build_panes(config_dir), 1)

        self._build_footer_contents()
        self.nav.group.buttons()[0].setChecked(True)
        self.changes = Changes(self.panes.values())
        self._refresh_dirty()
        for pane in self.panes.values():
            pane.edited.connect(self._mark_dirty)

    # -- structure -------------------------------------------------------

    def _build_panes(self, config_dir: Path | None) -> QWidget:
        self.capture_pane = CapturePane(config_dir)
        self.saving_pane = SavingPane(config_dir)
        self.annotation_pane = AnnotationPane(config_dir)
        self.watermark_pane = WatermarkPane(config_dir)
        self.hide_pane = HidePane(config_dir)
        self.tray_pane = TrayPane(config_dir)
        by_id: dict[str, Pane] = {
            "capture": self.capture_pane,
            "saving": self.saving_pane,
            "ink": self.annotation_pane,
            "watermark": self.watermark_pane,
            "hide": self.hide_pane,
            "tray": self.tray_pane,
        }
        # In the rail's own order and looked up by id, so a page added to
        # `tokens.SETTINGS_NAV` cannot open under another page's row.
        self.panes = {identifier: by_id[identifier] for identifier, _i, _l in tokens.SETTINGS_NAV}
        self._stack = QStackedWidget()
        self._stack.setStyleSheet("background: transparent;")
        for pane in self.panes.values():
            self._stack.addWidget(_scrolling(pane))
        return self._stack

    def _show_pane(self, index: int) -> None:
        self._stack.setCurrentIndex(index)

    # -- footer ----------------------------------------------------------

    def _build_footer_contents(self) -> None:
        self._dirty_label = QLabel()
        self._dirty_label.setFont(ui_font(12, 400))
        self.footer_left.addWidget(self._dirty_label)

        cancel = SecondaryButton(tr("Cancel"))
        cancel.clicked.connect(self._cancel)
        self.footer_right.addWidget(cancel)

        # No tick on the label: it is a text glyph, so Windows paints it
        # from a symbol font that does not match the label beside it and
        # reads as ragged. A primary action does not need decoration --
        # Cancel next to it has none.
        save = AccentButton(tr("Save"))
        save.clicked.connect(self._save)
        self.footer_right.addWidget(save)

    def _refresh_dirty(self) -> None:
        if self.changes.dirty:
            self._say(tr("Unsaved changes"), tokens.Win.WARN_FG)
        else:
            self._say(tr("Everything saved"), tokens.Win.TEXT_FAINT)

    def _say(self, text: str, colour: str) -> None:
        self._dirty_label.setText(text)
        self._dirty_label.setStyleSheet(f"color: {colour};")

    def _mark_dirty(self) -> None:
        self.changes.dirty = True
        self._refresh_dirty()

    # -- behaviour -------------------------------------------------------

    def _report_problem(self) -> None:
        if self._on_report_problem is not None:
            self._on_report_problem()

    def _cancel(self) -> None:
        self.close()

    def closeEvent(self, event) -> None:
        # Here and not in `_cancel`, so the title bar, Alt+F4 and quitting
        # ask as well.
        if self.changes.dirty and not self._confirm_discard():
            event.ignore()
            return
        self.changes.dirty = False
        super().closeEvent(event)

    def _confirm_discard(self) -> bool:
        answer = QMessageBox.question(
            self,
            tr("Discard changes?"),
            tr("Settings have been changed but not saved. Discard them?"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard

    def _save(self) -> None:
        for pane in self.panes.values():
            refusal = pane.refusal()
            if refusal is not None:
                QMessageBox.warning(self, *refusal)
                return

        problems = self.changes.write()
        if problems:
            # Stays open and stays dirty: the window closing is what tells
            # the user their settings are somewhere safe, so a window that
            # closes on a failed write is the app lying about it. Every
            # value is still in the controls, so a fixed permission and a
            # second Save loses nothing.
            QMessageBox.warning(
                self, tr("Could not save your settings"), "\n\n".join(problems)
            )
            return
        self.changes.dirty = False
        self._refresh_dirty()
        if self._on_saved is not None:
            self._on_saved()
        # Keep Settings open so Save is an action, not an accidental Done
        # button.  The explicit confirmation remains until the next edit,
        # when `_mark_dirty()` replaces it with "Unsaved changes".
        self._say(tr("Settings saved"), tokens.Win.OK_FG)


def _scrolling(pane: Pane) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    # Panes wrap; they never scroll sideways. A horizontal scrollbar
    # here hides the right-hand control of every row behind it.
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    # Scoped to the scroll area itself: an unqualified rule here
    # would also claim its scrollbar, and beat the window's own
    # sheet to it.
    scroll.setStyleSheet("QScrollArea { background: transparent; }" + scrollbar_style())
    scroll.setWidget(pane)
    return scroll


# `app` imports this name; the class was a QDialog before the redesign.
SettingsDialog = SettingsWindow
