"""Where the capture card shows."""

from __future__ import annotations

from .... import platform, setup_desktop
from ....i18n import tr
from ... import kit
from ...page import Page


def corner_row(page: Page) -> kit.SettingRow:
    """Greyed while the notifications are off, and absent where the desktop
    shows its own notification instead of a card."""
    names = _names()
    chosen = setup_desktop.load_card_corner(page.config_dir)
    page.corner = kit.CornerPicker(
        list(names.items()), chosen, tr("Where the capture card shows")
    )
    page.bind(page.corner, "card_corner")
    row = kit.SettingRow(tr("Where the capture card shows"), _note(names[chosen]), page.corner)
    page.corner.changed.connect(lambda value: row.set_description(_note(names[value])))
    row.setEnabled(page.confirmations.value())
    page.confirmations.changed.connect(row.setEnabled)
    if not platform.current.shows_result_card():
        row.hide()
    return row


def _note(place: str) -> str:
    return tr("On the monitor you captured. Now: {place}.", place=place)


def _names() -> dict[str, str]:
    return {
        "bottom_right": tr("Bottom right"),
        "bottom_left": tr("Bottom left"),
        "top_right": tr("Top right"),
        "top_left": tr("Top left"),
        "bottom_centre": tr("Bottom centre"),
        "top_centre": tr("Top centre"),
    }
