"""The bar's two labelled pills: the capture-mode chip and the review window's
Done."""

from __future__ import annotations

from snipux import design

from .buttons import _PillButton


def capture_chip() -> _PillButton:
    label, _icon, _note = design.tokens.CAPTURE_MODES[0]  # "Region", the bar's default
    metric = design.tokens.Metric
    chip = _PillButton(
        "chevron",
        label,
        icon_size=14,
        # Neutral, not accent: the primary action is the *only*
        # accent-filled control in the bar.
        text_color=design.color("TEXT_PRIMARY"),
        bg_color=design.color("BAR_BORDER"),
        icon_after=True,
        pad_left=metric.CHIP_PAD_L,
        pad_right=metric.CHIP_PAD_R,
        tooltip="Capture mode",
    )
    chip.setFixedHeight(design.tokens.BarMetric.BTN)
    return chip


def done_button() -> _PillButton:
    """The review window's primary action, `Done`: its footer already
    owns the exports.

    It leads the bar rather than trailing it, and carries the accent --
    the one control in the bar that may.
    """
    metric = design.tokens.BarMetric
    button = _PillButton(
        "check",
        "Done",
        icon_size=metric.SPLIT_ICON,
        text_color=design.bar_color("ACCENT_FG"),
        bg_color=design.bar_color("ACCENT"),
        icon_after=False,
        pad_left=metric.SPLIT_PAD_H,
        pad_right=metric.SPLIT_PAD_H,
        tooltip="Done",
    )
    button.setFixedHeight(metric.BTN)
    return button
