"""The one stylesheet the Settings window carries.

Widgets name their look with the `kit` property rather than styling
themselves, so that setting this sheet again is all it takes to recolour the
window when the accent changes.
"""

from __future__ import annotations

from PySide6.QtGui import QColor

from ...winchrome import scrollbar_style
from . import palette as p


def stylesheet() -> str:
    return scrollbar_style() + _text() + _buttons() + _segments() + _fields() + _pieces()


def _text() -> str:
    return "".join(
        f'QLabel[kit="{kind}"] {{ color: {colour}; background: transparent; }}'
        f'QLabel[kit="{kind}"]:disabled {{ color: {p.faded(colour)}; }}'
        for kind, colour in (
            ("title", p.TEXT),
            ("subtitle", p.TEXT_2),
            ("section", p.TEXT_2),
            ("label", p.TEXT),
            ("description", p.TEXT_2),
            ("warning", p.WARN),
            ("preview", p.accent()),
        )
    )


def _buttons() -> str:
    ring = f"border: 2px solid {p.accent()};"
    return f"""
    QPushButton[kit="button"], QPushButton[kit="chip"] {{
        background: {p.BG_CONTROL}; color: {p.TEXT};
        border: 1px solid {p.LINE_CONTROL}; border-radius: {p.CONTROL_RADIUS}px;
        padding: 0 14px; }}
    QPushButton[kit="chip"] {{ border-radius: {p.SEGMENT_RADIUS}px; padding: 0 10px; }}
    QPushButton[kit="button"]:hover, QPushButton[kit="chip"]:hover {{
        background: {p.BG_CONTROL_HOVER}; }}
    QPushButton[kit="button"]:disabled, QPushButton[kit="chip"]:disabled {{
        color: {p.faded(p.TEXT)}; background: {p.faded(p.BG_CONTROL)};
        border-color: {p.faded(p.LINE_CONTROL)}; }}
    QPushButton[kit="primary"] {{ background: {p.accent()}; color: {p.accent_ink()};
        border: 1px solid {p.accent()}; border-radius: {p.CONTROL_RADIUS}px;
        padding: 0 16px; font-weight: 600; }}
    QPushButton[kit="primary"]:hover {{ background: {_lighter(p.accent())}; }}
    QPushButton[kit="primary"]:disabled {{ background: {p.faded(p.accent(), 0.3)};
        border-color: transparent; color: {p.faded(p.accent_ink(), 0.6)}; }}
    QPushButton[kit="primary"][ring="true"] {{ border: 2px solid {p.TEXT_STRONG}; }}
    QPushButton[kit="ghost"] {{ background: transparent; color: {p.TEXT_2};
        border: 2px solid transparent; border-radius: {p.SEGMENT_RADIUS}px;
        padding: 0 8px; }}
    QPushButton[kit="ghost"]:hover {{ background: {p.BG_CHIP}; color: {p.TEXT}; }}
    QPushButton[kit="ghost"][ring="true"] {{ {ring} }}
    QPushButton[kit="icon"] {{ background: transparent; border: none;
        border-radius: {p.CONTROL_RADIUS}px; }}
    QPushButton[kit="icon"]:hover {{ background: {p.BG_CHIP}; }}
    QPushButton[kit="link"] {{ background: transparent; border: 2px solid transparent;
        border-radius: 4px; color: {p.TEXT_2}; padding: 0; margin-left: -2px;
        text-align: left; }}
    QPushButton[kit="link"]:hover {{ color: {p.TEXT_STRONG}; }}
    QPushButton[kit="nav"] {{ background: transparent; color: {p.TEXT_NAV};
        border: 2px solid transparent; border-radius: {p.CONTROL_RADIUS}px;
        padding: 0 8px; text-align: left; }}
    QPushButton[kit="nav"]:hover {{ background: {p.BG_NAV_HOVER}; }}
    QPushButton[kit="nav"]:checked {{ background: {p.BG_NAV_ON}; color: {p.TEXT_STRONG}; }}
    QPushButton[kit="button"][ring="true"], QPushButton[kit="chip"][ring="true"],
    QPushButton[kit="icon"][ring="true"], QPushButton[kit="link"][ring="true"],
    QPushButton[kit="nav"][ring="true"] {{ {ring} }}
    """


def _lighter(colour: str) -> str:
    return QColor(colour).lighter(112).name()


def _segments() -> str:
    return f"""
    QFrame[kit="segmented"] {{ background: {p.BG_INPUT};
        border: 1px solid {p.LINE_SOFT}; border-radius: 9px; }}
    QPushButton[kit="segment"] {{ background: transparent; color: {p.TEXT_2};
        border: 2px solid transparent; border-radius: {p.SEGMENT_RADIUS}px;
        padding: 0 10px; }}
    QPushButton[kit="segment"]:hover {{ color: {p.TEXT}; }}
    QPushButton[kit="segment"]:checked {{ background: {p.BG_SEGMENT_ON};
        color: {p.TEXT_STRONG}; }}
    QPushButton[kit="segment"]:disabled {{ color: {p.faded(p.TEXT_2)}; }}
    QPushButton[kit="segment"]:checked:disabled {{
        background: {p.faded(p.BG_SEGMENT_ON)}; color: {p.faded(p.TEXT_STRONG)}; }}
    QPushButton[kit="segment"][ring="true"] {{ border: 2px solid {p.accent()}; }}
    """


def _fields() -> str:
    return f"""
    QLineEdit[kit="field"], QComboBox[kit="dropdown"] {{
        background: {p.BG_INPUT}; color: {p.TEXT};
        border: 1px solid {p.LINE_CONTROL}; border-radius: {p.CONTROL_RADIUS}px;
        padding: 0 11px; selection-background-color: {p.accent()};
        selection-color: {p.BG_INPUT}; }}
    QLineEdit[kit="field"]:focus {{ border: 1px solid {p.accent()}; }}
    QComboBox[kit="dropdown"]::drop-down {{ border: none; width: 28px; }}
    QComboBox[kit="dropdown"]::down-arrow {{ image: none; }}
    QComboBox[kit="dropdown"][ring="true"] {{ border: 2px solid {p.accent()}; }}
    QLineEdit[kit="field"]:disabled, QComboBox[kit="dropdown"]:disabled {{
        color: {p.faded(p.TEXT)}; border-color: {p.faded(p.LINE_CONTROL)}; }}
    QComboBox[kit="dropdown"] QAbstractItemView {{ background: {p.BG_CONTROL};
        color: {p.TEXT}; border: 1px solid {p.LINE_CONTROL}; outline: none;
        selection-background-color: {p.BG_CONTROL_HOVER};
        selection-color: {p.TEXT_STRONG}; }}
    """


def _pieces() -> str:
    return f"""
    QLabel[kit="badge"] {{ background: {p.BADGE_BG}; color: {p.BADGE_TEXT};
        border-radius: 10px; padding: 0 7px; }}
    QLabel[kit="kbd"] {{ background: {p.BG_CHIP}; color: {p.TEXT};
        border: 1px solid #343941; border-bottom-width: 2px;
        border-radius: {p.SEGMENT_RADIUS}px; padding: 0 8px; }}
    QFrame[kit="tag"] {{ background: {p.BG_CHIP};
        border: 1px solid {p.LINE_CONTROL}; border-radius: 7px; }}
    QFrame[kit="tag"] QLabel {{ color: {p.TEXT}; background: transparent; border: none; }}
    """
