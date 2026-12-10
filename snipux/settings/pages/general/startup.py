"""Whether Snipux starts with the session, and what it puts in the tray."""

from __future__ import annotations

from .... import platform, setup_desktop
from ....design import tokens
from ....i18n import tr
from ... import kit

_SETTINGS_COMMAND = "snipux --settings"
_QUIT_COMMAND = "snipux --quit"


class StartupCard(kit.Card):
    """The `tray_toggles`. Each saves only its own entry: "startup" shows
    what the desktop says, and seeing it off is not the user turning it
    off."""

    def __init__(self, page):
        super().__init__()
        self._page = page
        stored = setup_desktop.load_tray_toggles(page.config_dir)
        self.startup = kit.ToggleRow(
            tr("Start with the session"),
            tr("Sits in the background so your shortcuts work from login."),
            _starts_at_login(stored["startup"]),
        )
        self.tray = _tray_row(stored["tray"])
        self.recent = kit.ToggleRow(tr("Recent saves in the tray menu"), "", stored["recent"])
        for row in (self.startup, self.tray, self.recent):
            self.add(row)
        self.startup.changed.connect(self._set_startup)
        self.tray.changed.connect(self._set_tray)
        self.recent.changed.connect(lambda on: self._save("recent", on))
        self._follow_tray(stored["tray"])

    def _save(self, key: str, on: bool) -> bool:
        return self._page.apply(
            "tray_toggles",
            lambda: setup_desktop.save_tray_toggles({key: on}, self._page.config_dir),
        )

    def _set_tray(self, on: bool) -> None:
        self._save("tray", on)
        self._follow_tray(on)

    def _follow_tray(self, on: bool) -> None:
        self.recent.setEnabled(on)
        self.recent.set_description(
            tr("Lists the last {count}. Files stay on disk either way.",
               count=tokens.TRAY_SAVES)
            if on else tr("Needs the tray icon.")
        )

    def _set_startup(self, on: bool) -> None:
        changed = _set_start_at_login(on)
        problem = "" if changed else tr(
            "Snipux could not change whether it starts with the session."
        )
        saved = self._page.apply(
            "tray_toggles",
            lambda: changed and setup_desktop.save_tray_toggles(
                {"startup": on}, self._page.config_dir
            ),
            problem,
        )
        if not saved:
            self.startup.set_value(_starts_at_login(not on))


def _tray_row(on: bool) -> kit.ToggleRow:
    note = _tray_note(kit.code(_SETTINGS_COMMAND), kit.code(_QUIT_COMMAND))
    row = kit.ToggleRow(tr("Show a tray icon"), note, on)
    # Read aloud, the markup around the commands would be noise.
    row.toggle.setAccessibleDescription(_tray_note(_SETTINGS_COMMAND, _QUIT_COMMAND))
    return row


def _tray_note(settings: str, quit_command: str) -> str:
    return tr(
        "Off, the shortcuts still work. Run {settings} to get back here, {quit} to stop it.",
        settings=settings, quit=quit_command,
    )


def _starts_at_login(otherwise: bool) -> bool:
    """What is true, not what was last chosen here: the desktop's own
    startup settings change this as well."""
    try:
        return platform.current.starts_at_login()
    except platform.UnimplementedPlatformError:
        return otherwise


def _set_start_at_login(enabled: bool) -> bool:
    try:
        return platform.current.set_start_at_login(enabled)
    except platform.UnimplementedPlatformError:
        return False
