"""The Tray & startup page."""

from __future__ import annotations

from pathlib import Path

from .. import platform, setup_desktop
from ..design import tokens
from ..i18n import ENGLISH, LANGUAGES, SYSTEM, tr
from ..winchrome import SectionHeading
from .pane import Pane
from .radio import RadioGroup
from .rows import ControlRow, SwitchRow
from .select import Select


class TrayPane(Pane):
    def __init__(self, config_dir: Path | None = None):
        super().__init__(config_dir)
        stored = setup_desktop.load_tray_toggles(config_dir)
        # What is true, not what was last chosen here: the desktop's own
        # startup settings change this as well.
        try:
            stored["startup"] = platform.current.starts_at_login()
        except platform.UnimplementedPlatformError:
            pass
        self.rows: dict[str, SwitchRow] = {}
        for identifier, label, note, default in tokens.TRAY_TOGGLES:
            row = SwitchRow(label, note, stored.get(identifier, default))
            row.switch.toggled.connect(self.edited)
            self.rows[identifier] = row
        self.recents = RadioGroup(
            tokens.RECENTS_STYLES, setup_desktop.load_recents_style(config_dir), self
        )
        self.recents.changed.connect(self.edited)
        self.accent = Select(
            [(name, label, None) for name, label, _colour in tokens.ACCENTS],
            setup_desktop.load_accent(config_dir), self,
        )
        self.accent.changed.connect(self.edited)
        self.language = Select(_language_options(), setup_desktop.load_language(config_dir), self)
        self.language.changed.connect(self.edited)
        self._fill(
            SectionHeading(tr("Tray & startup")),
            *self.rows.values(),
            None,
            SectionHeading(tr("Show recents as")),
            *self.recents.cards.values(),
            None,
            SectionHeading(tr("Looks")),
            ControlRow(
                tr("Accent colour"), tr("Used by what opens after you press Save."),
                self.accent,
            ),
            ControlRow(
                tr("Language"), tr("Applies the next time Snipux starts."), self.language
            ),
        )

    def values(self) -> dict:
        return {
            "tray_toggles": {key: row.switch.isChecked() for key, row in self.rows.items()},
            "recents_style": self.recents.value(),
            "accent": self.accent.value(),
            "language": self.language.value(),
        }

    def write(self, name: str, value, before) -> str:
        if name != "tray_toggles":
            return super().write(name, value, before)
        # Only the ones changed. What "startup" shows comes from outside
        # the config, and seeing it off is not the user turning it off.
        changed = {key: on for key, on in value.items() if on != before[key]}
        if "startup" in changed and not _set_start_at_login(changed["startup"]):
            return tr("Snipux could not change whether it starts with the session.")
        saved = setup_desktop.save_tray_toggles(changed, self._config_dir)
        return "" if saved else self.cannot_write()


def _language_options() -> list[tuple[str, str, None]]:
    """Following the system first, then each language by its own name,
    English last: the one already showing needs finding least."""
    own_names = [(code, name, None) for code, name in LANGUAGES.items() if code != ENGLISH]
    return [
        (SYSTEM, tr("Same as the system"), None),
        *own_names,
        (ENGLISH, LANGUAGES[ENGLISH], None),
    ]


def _set_start_at_login(enabled: bool) -> bool:
    try:
        return platform.current.set_start_at_login(enabled)
    except platform.UnimplementedPlatformError:
        return False
