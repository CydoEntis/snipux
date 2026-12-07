"""The stylesheets the controls in Settings share, and the chevron on the ones
that open."""

from __future__ import annotations

from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QPushButton

from .. import design
from ..design import tokens

# Every control on the right of a `ControlRow` is this wide, so the column
# of them lines up down the pane.
CONTROL_W = 220


def rgba(token_name: str) -> str:
    """A `Win` colour+alpha pair as a stylesheet rgba() string.

    Goes through `design.win_color` rather than re-typing the percentage,
    so the alpha in the stylesheet and the alpha in tokens.py cannot drift.
    """
    colour = design.win_color(token_name)
    return (
        f"rgba({colour.red()}, {colour.green()}, {colour.blue()}, "
        f"{colour.alphaF():.2f})"
    )


def field_style() -> str:
    """The Settings text field."""
    win, metric = tokens.Win, tokens.WinMetric
    return (
        f"QLineEdit {{ background: {win.FIELD_BG};"
        f" border: 1px solid {win.FIELD_BORDER};"
        f" border-radius: {metric.CONTROL_RADIUS}px;"
        f" color: {win.TEXT_PRIMARY}; padding: 0 11px; }}"
        f"QLineEdit:focus {{ border-color: {win.ICON_IDLE}; }}"
    )


def dropdown_style(padding_left: int) -> str:
    """A button that reads as a field: the text field's own ground, with
    room at the right for the chevron `paintEvent` draws."""
    win, metric = tokens.Win, tokens.WinMetric
    return (
        f"QPushButton {{ text-align: left; background: {win.FIELD_BG};"
        f" border: 1px solid {win.FIELD_BORDER};"
        f" border-radius: {metric.CONTROL_RADIUS}px; color: {win.TEXT_PRIMARY};"
        f" padding: 0 30px 0 {padding_left}px; }}"
        f"QPushButton:hover {{ border-color: {win.CONTROL_BORDER_HOVER}; }}"
        f"QPushButton:focus {{ border-color: {win.ICON_IDLE}; }}"
    )


def menu_style() -> str:
    win, metric = tokens.Win, tokens.WinMetric
    return (
        f"QMenu {{ background: {win.CHROME_BG}; border: 1px solid {win.CONTROL_BORDER_HOVER};"
        f" border-radius: {metric.CONTROL_RADIUS}px; padding: 4px; }}"
        f"QMenu::item {{ color: {win.TEXT_SECONDARY}; padding: 6px 16px 6px 8px;"
        f" border-radius: 6px; }}"
        f"QMenu::item:selected {{ background: {win.ROW_HOVER}; color: {win.TEXT_PRIMARY}; }}"
        f"QMenu::icon {{ padding-left: 8px; }}"
    )


def paint_chevron(button: QPushButton) -> None:
    painter = QPainter(button)
    size = 12
    design.icon("chevron", tokens.Win.ICON_IDLE).paint(
        painter, button.width() - size - 11, (button.height() - size) // 2, size, size
    )
    painter.end()
