"""Qt's own question boxes, in Snipux's colours.

A QMessageBox takes its colours from whatever Qt style the desktop set, and on
some dark setups (Omarchy) that gave black text on a black box: the window
dimmed behind it, two buttons with no words, and nothing to say what was
being asked. Setting them here, for every box, is what makes one readable
wherever it is asked from.
"""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from snipux.design import tokens


def stylesheet() -> str:
    win = tokens.Win
    return f"""
QMessageBox {{ background: {win.WINDOW_BG}; }}
QMessageBox QLabel {{ color: {win.TEXT_PRIMARY}; }}
QMessageBox QPushButton {{
    background: {win.CONTROL_BG}; color: {win.TEXT_PRIMARY};
    border: 1px solid {win.CONTROL_BORDER}; border-radius: 8px;
    padding: 6px 16px; min-width: 72px;
}}
QMessageBox QPushButton:hover {{
    background: {win.CONTROL_BG_HOVER}; border-color: {win.CONTROL_BORDER_HOVER};
}}
QMessageBox QPushButton:focus {{ border-color: {win.FOCUS_RING}; }}
"""


def style_message_boxes(app: QApplication) -> None:
    app.setStyleSheet(app.styleSheet() + stylesheet())
