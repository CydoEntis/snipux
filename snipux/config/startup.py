"""How snipux is installed and started: the records first launch and an upgrade
leave, and what the tray and login start do."""

from __future__ import annotations

from pathlib import Path

from ..design import tokens
from . import store


def load_setup_complete(config_dir: Path | None = None) -> bool:
    """Whether desktop integration has already run once -- either an
    explicit `--setup`, or the app's own first-launch run of it (SNX-95).

    `app`'s resident startup reads this before doing anything, so a
    second and every later launch skips straight past desktop integration
    rather than rewriting the same `.desktop`/autostart/icon files and
    rebinding the same shortcut every single time it starts.
    """
    return store.read(config_dir).get("setup_complete") is True


def save_setup_complete(enabled: bool, config_dir: Path | None = None) -> bool:
    """Record whether desktop integration has run -- see
    `load_setup_complete`. Stored in the same `config.json` `forget_shortcut`
    (and so `run_remove`) already deletes, which is what makes `--remove`
    clearing this record, so a later launch sets up again, fall out for
    free rather than needing its own removal step.
    """
    return store.write("setup_complete", bool(enabled), config_dir)


def load_integration_target(config_dir: Path | None = None) -> str:
    """Which snipux the desktop entries currently point at, as
    `find_console_script()` reported it when they were written.

    Kept because "setup has run" is not the same question as "setup points
    at *this* build". Someone who installs the Windows installer over a pip
    install, or the .deb over a pipx one, has shortcuts naming a binary
    that is still on disk and is no longer the one they just installed --
    so the app they launch from the Start Menu, and the one autostart
    brings back at login, is the old one. Silently.
    """
    stored = store.read(config_dir).get("integration_target")
    return stored if isinstance(stored, str) else ""


def save_integration_target(target: str, config_dir: Path | None = None) -> bool:
    return store.write("integration_target", target, config_dir)


# Bumped whenever --setup starts writing something it did not before, so the
# first launch after an upgrade writes it once, without anyone having to run
# --setup by hand. 2: the editors' launcher entries and Open With.
# 3: the Windows editor shortcuts get their own AppUserModelID, without
# which the Start Menu hid them behind the Snipux entry; and the app icon
# at every size is the bracket mark, so the installed icon is rewritten.
# 4: one editor entry in place of the image editor's and the video editor's.
# 5: on KDE Plasma, the shortcuts and the entry KWin's screenshot looks for.
INTEGRATION_REVISION = 5


def load_integration_revision(config_dir: Path | None = None) -> int:
    """The `INTEGRATION_REVISION` the desktop entries were last written at
    -- 1 for entries written before this record existed."""
    stored = store.read(config_dir).get("integration_revision")
    if isinstance(stored, int) and not isinstance(stored, bool):
        return stored
    return 1


def save_integration_revision(revision: int, config_dir: Path | None = None) -> bool:
    return store.write("integration_revision", revision, config_dir)


def load_check_updates(config_dir: Path | None = None) -> bool:
    """Whether Snipux asks about updates by itself. On unless switched off;
    asking from the tray is not affected."""
    return store.read(config_dir).get("check_updates") is not False


def save_check_updates(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("check_updates", bool(enabled), config_dir)


def load_update_channel(config_dir: Path | None = None) -> str:
    """`stable`, or `nightly` for someone who has asked to be offered the
    builds made from `dev` each night as well. Anything else reads as
    stable: a value nobody wrote must not sign someone up for untested
    builds."""
    stored = store.read(config_dir).get("update_channel")
    return stored if stored in tokens.UPDATE_CHANNELS else tokens.UPDATE_CHANNEL_DEFAULT


def save_update_channel(channel: str, config_dir: Path | None = None) -> bool:
    return store.write("update_channel", channel, config_dir)


def load_update_checked_on(config_dir: Path | None = None) -> str:
    """The date of the last update check, as `YYYY-MM-DD`, or empty.

    A date and not a timestamp: the check runs on the first launch after
    the day turns over, so the only question ever asked of this is "was
    that today", and a date answers it without any arithmetic about
    timezones or clocks that moved.
    """
    stored = store.read(config_dir).get("update_checked_on")
    return stored if isinstance(stored, str) else ""


def save_update_checked_on(day: str, config_dir: Path | None = None) -> bool:
    return store.write("update_checked_on", day, config_dir)


def load_updating_to(config_dir: Path | None = None) -> str:
    """The version an update was about to start, until it has, or empty."""
    stored = store.read(config_dir).get("updating_to")
    return stored if isinstance(stored, str) else ""


def save_updating_to(version: str, config_dir: Path | None = None) -> bool:
    return store.write("updating_to", version, config_dir)


def load_tray_toggles(config_dir: Path | None = None) -> dict:
    """The `tokens.TRAY_TOGGLES`, each falling back to its own default
    rather than to False -- they ship on.
    """
    stored = store.read(config_dir).get("tray_toggles")
    stored = stored if isinstance(stored, dict) else {}
    return {
        identifier: bool(stored.get(identifier, default))
        for identifier, _label, _note, default in tokens.TRAY_TOGGLES
    }


def save_tray_toggles(values: dict, config_dir: Path | None = None) -> bool:
    """Record `values`, leaving every toggle they do not name as it was."""
    stored = store.read(config_dir).get("tray_toggles")
    known = {identifier for identifier, _label, _note, _default in tokens.TRAY_TOGGLES}
    kept = {
        key: value for key, value in stored.items() if key in known
    } if isinstance(stored, dict) else {}
    return store.write(
        "tray_toggles", {**kept, **{k: bool(v) for k, v in values.items()}}, config_dir
    )


def load_pip_notice_shown(config_dir: Path | None = None) -> bool:
    """Whether a pip install has been told to switch to the installer."""
    return store.read(config_dir).get("pip_notice_shown") is True


def save_pip_notice_shown(shown: bool, config_dir: Path | None = None) -> bool:
    return store.write("pip_notice_shown", bool(shown), config_dir)
