"""The bar's labelled pill: the capture-mode chip."""

from __future__ import annotations

from snipux import design
from snipux.i18n import tr

from .buttons import _PillButton


def capture_chip() -> _PillButton:
    label, _icon, _note = design.tokens.CAPTURE_MODES[0]  # "Region", the bar's default
    metric = design.tokens.Metric
    chip = _PillButton(
        "chevron",
        design.tokens.mode_label(label),
        icon_size=14,
        # Neutral, not accent: the primary action is the *only*
        # accent-filled control in the bar.
        text_color=design.color("TEXT_PRIMARY"),
        bg_color=design.color("BAR_BORDER"),
        icon_after=True,
        pad_left=metric.CHIP_PAD_L,
        pad_right=metric.CHIP_PAD_R,
        tooltip=tr("Capture mode"),
    )
    chip.setFixedHeight(design.tokens.BarMetric.BTN)
    return chip
