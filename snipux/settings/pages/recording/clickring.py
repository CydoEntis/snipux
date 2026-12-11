"""The ring the editor draws round a click."""

from __future__ import annotations

from .... import setup_desktop
from ....design import tokens
from ....i18n import tr
from ... import kit


class ClickRingGroup:
    def __init__(self, page):
        self.colour = kit.Swatches(
            _colours(),
            setup_desktop.load_click_ring_colour(page.config_dir),
            tr("Click ring colour"),
            small=True,
        )
        self.size = kit.Segmented(
            [(size, label) for size, label, _scale in tokens.CLICK_RING_SIZES],
            setup_desktop.load_click_ring_size(page.config_dir),
            tr("Click ring size"),
        )
        page.bind(self.colour, "click_ring_colour")
        page.bind(self.size, "click_ring_size")
        page.section(tr("Click ring"), kit.Card(
            kit.SettingRow(
                tr("Click ring colour"), tr("For rings added in the editor."), self.colour
            ),
            kit.SettingRow(tr("Click ring size"), "", self.size),
        ))

    def restyle(self) -> None:
        self.colour.set_options(_colours())


def _colours() -> list[tuple[str, str, str]]:
    return [
        (value, name, kit.palette.accent() if value == "accent" else value)
        for value, name in setup_desktop.click_ring_colours()
    ]
