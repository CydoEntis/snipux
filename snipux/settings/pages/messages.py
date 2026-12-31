"""Where Snipux's short messages show in its windows."""

from __future__ import annotations

from ... import setup_desktop
from ...i18n import tr
from .. import kit
from ..page import Page


def place_names() -> dict[str, str]:
    return {
        "bottom_right": tr("Bottom right"),
        "bottom_left": tr("Bottom left"),
        "top_right": tr("Top right"),
        "top_left": tr("Top left"),
        "bottom_centre": tr("Bottom center"),
        "top_centre": tr("Top center"),
    }


def toast_row(page: Page) -> kit.SettingRow:
    names = place_names()
    chosen = setup_desktop.load_toast_place(page.config_dir)
    page.toast_place = kit.CornerPicker(
        list(names.items()), chosen, tr("Where messages show")
    )
    page.bind(page.toast_place, "toast_place")
    row = kit.SettingRow(
        tr("Where messages show"), _toast_note(names[chosen]), page.toast_place
    )
    page.toast_place.changed.connect(
        lambda value: row.set_description(_toast_note(names[value]))
    )
    return row


def _toast_note(place: str) -> str:
    return tr("Such as Saved or Copied. Recents and Settings do the same. Now: {place}.", place=place)
