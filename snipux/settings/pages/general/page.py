"""The General page."""

from __future__ import annotations

from PySide6.QtCore import Signal

from .... import setup_desktop
from ....design import tokens
from ....i18n import ENGLISH, LANGUAGES, SYSTEM, tr
from ... import kit
from ...page import Page
from .channel import channel_row, check_row
from .corner import corner_row
from .recents import recents_cards
from .startup import StartupCard


class GeneralPage(Page):
    identifier = "general"
    name = tr("General")
    summary = tr("How Snipux starts, where it lives, and how it looks.")
    icon = "sliders"
    search = (
        tr("Start with the session"),
        tr("Show a tray icon"),
        tr("Recent saves in the tray menu"),
        tr("Copied and Saved notifications"),
        tr("Where the capture card shows"),
        tr("Check for updates automatically"),
        tr("Updates: stable or nightly"),
        tr("Check for updates"),
        tr("Count me as a user"),
        tr("Recents: clothesline, stack or grid"),
        tr("Accent colour"),
        tr("Language"),
    )

    update_requested = Signal()

    def build(self) -> None:
        self.startup = StartupCard(self)
        self.section(tr("Startup"), self.startup)
        self.section(tr("Notifications and updates"), self._build_notices())
        self._build_recents()
        self.section(tr("Appearance"), kit.Card(self._accent_row(), self._language_row()))

    def _build_notices(self) -> kit.Card:
        self.confirmations = kit.ToggleRow(
            tr("Copied and Saved notifications"),
            tr("Says when a capture was copied or saved. Errors show either way."),
            setup_desktop.load_confirmations(self.config_dir),
        )
        self.bind(self.confirmations, "confirmations")
        self.card_corner = corner_row(self)
        self.check_updates = kit.ToggleRow(
            tr("Check for updates automatically"),
            tr("Asks GitHub once a day. Off, “Check for updates” in the tray still works."),
            setup_desktop.load_check_updates(self.config_dir),
        )
        self.bind(self.check_updates, "check_updates")
        self.update_row = check_row(self)
        return kit.Card(
            self.confirmations, self.card_corner, self.check_updates,
            channel_row(self), self.update_row, self._count_usage_row(),
        )

    def _count_usage_row(self) -> kit.ToggleRow:
        self.count_usage = kit.ToggleRow(
            tr("Count me as a user"),
            tr(
                "Once a day, Snipux tells snipux.com its version, update channel, "
                "OS and how it was installed. Nothing else."
            ),
            setup_desktop.load_count_usage(self.config_dir),
        )
        self.bind(self.count_usage, "count_usage")
        return self.count_usage

    def _build_recents(self) -> None:
        intro = kit.description(
            tr("How the Recents shortcut shows what you copied and saved lately.")
        )
        intro.setContentsMargins(4, 0, 0, 0)
        self.recents = recents_cards(setup_desktop.load_recents_style(self.config_dir))
        self.bind(self.recents, "recents_style")
        self.section(tr("Recents"), intro, self.recents)

    def _accent_row(self) -> kit.SettingRow:
        chosen = setup_desktop.load_accent(self.config_dir)
        self.accent = kit.Swatches(tokens.ACCENTS, chosen, tr("Accent colour"))
        self.bind(self.accent, "accent")
        row = kit.SettingRow(tr("Accent colour"), _accent_note(chosen), self.accent)
        self.accent.changed.connect(lambda name: row.set_description(_accent_note(name)))
        self.accent_row = row
        return row

    def _language_row(self) -> kit.SettingRow:
        self.language = kit.Dropdown(
            _language_options(), setup_desktop.load_language(self.config_dir), tr("Language")
        )
        self.bind(self.language, "language")
        return kit.SettingRow(
            tr("Language"), tr("Applies the next time Snipux starts."), self.language
        )


def _accent_note(chosen: str) -> str:
    names = {name: label for name, label, _colour in tokens.ACCENTS}
    return tr(
        "Used in the overlay and windows Snipux opens. Now: {name}.", name=names[chosen]
    )


def _language_options() -> list[tuple[str, str]]:
    """Following the system first, then each language by its own name,
    English last: the one already showing needs finding least."""
    own_names = [(code, name) for code, name in LANGUAGES.items() if code != ENGLISH]
    return [(SYSTEM, tr("Same as the system")), *own_names, (ENGLISH, LANGUAGES[ENGLISH])]
