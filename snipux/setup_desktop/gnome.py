"""The snip shortcut as a GNOME custom keybinding."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from ..config import human_shortcut, load_shortcut, normalise_shortcut
from .launcher import shell_argument

MEDIA_KEYS_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
SLOT_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/snipux/"
SLOT_SCHEMA = f"{MEDIA_KEYS_SCHEMA}.custom-keybinding:{SLOT_PATH}"
_GSETTINGS_MODIFIERS = {
    "Control": "<Control>",
    "Alt": "<Alt>",
    "Shift": "<Shift>",
    "Super": "<Super>",
    # gsettings also emits these spellings; accepted on the way in so a
    # binding set by GNOME Settings round-trips rather than being rejected.
    "Primary": "<Control>",
    "Meta": "<Super>",
}


def to_gsettings(shortcut: str) -> str:
    """`Control+Alt+S` -> `<Control><Alt>s`, the only form GNOME stores."""
    normalised = normalise_shortcut(shortcut) or shortcut
    *modifiers, key = normalised.split("+")
    prefix = "".join(_GSETTINGS_MODIFIERS.get(m, f"<{m}>") for m in modifiers)
    return prefix + (key.lower() if len(key) == 1 else key)


def _gsettings_string(text: str) -> str:
    """`text` for `gsettings set` on a string key.

    It takes a plain one as it is, but reads one that starts with a quote as
    a quoted value -- and refuses it when more follows the closing quote.
    """
    if not text.startswith(("'", '"')):
        return text
    return '"{}"'.format(text.replace("\\", "\\\\").replace('"', '\\"'))


def append_slot(current_keybindings: str) -> str:
    """Splice `SLOT_PATH` into gsettings' `custom-keybindings` list value,
    keeping whatever was already there.

    `current_keybindings` is a GVariant array-of-strings rendered as text,
    e.g. `"@as []"` (empty) or `"['/path/a/', '/path/b/']"`. Reusing the
    existing slot (rather than adding a second one) when it's already
    present is what makes running `--setup` twice safe; splicing rather
    than replacing is what keeps a shortcut the user bound by hand.
    """
    if f"'{SLOT_PATH}'" in current_keybindings:
        return current_keybindings
    if current_keybindings == "@as []":
        return f"['{SLOT_PATH}']"
    return current_keybindings.rstrip().rstrip("]") + f", '{SLOT_PATH}']"


def _read_keybindings() -> str | None:
    """gsettings' `custom-keybindings` list value, or None where it could not
    be read."""
    try:
        return subprocess.run(
            ["gsettings", "get", MEDIA_KEYS_SCHEMA, "custom-keybindings"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _gsettings(*commands: tuple[str, ...]) -> bool:
    """Run each `gsettings` command, stopping at the first to fail. Whether
    they all worked."""
    try:
        for command in commands:
            subprocess.run(["gsettings", *command], check=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return True


def bind_gnome_shortcut(exec_path: Path, shortcut: str | None = None) -> str:
    """Bind `shortcut` to `exec_path --snip` via GNOME's
    custom-keybindings mechanism, the same slot `packaging/install.sh` used
    to set up by hand -- see `docs/gnome-shortcut.md` for what this
    does and how to undo it.

    `shortcut` defaults to whatever `load_shortcut` remembers, which is
    what keeps a user's own choice from being stomped back to
    `DEFAULT_SHORTCUT` by the `--setup` that every `install.sh` run
    performs.

    Returns a one-line, human-readable report of what happened. Never
    raises: no `gsettings` (not GNOME) or the schema being unreadable is a
    normal, expected case here, not an error.
    """
    if shortcut is None:
        shortcut = load_shortcut()
    by_hand = (
        f"cannot bind {human_shortcut(shortcut)} automatically. "
        "See docs/gnome-shortcut.md to bind it by hand."
    )

    if shutil.which("gsettings") is None:
        return f"Note: gsettings not found -- {by_hand}"
    current = _read_keybindings()
    if current is None:
        return f"Note: could not read GNOME's custom-keybindings list -- {by_hand}"

    launcher_cmd = f"{shell_argument(exec_path)} --snip"
    if not _gsettings(
        ("set", MEDIA_KEYS_SCHEMA, "custom-keybindings", append_slot(current)),
        ("set", SLOT_SCHEMA, "name", "snipux"),
        ("set", SLOT_SCHEMA, "command", _gsettings_string(launcher_cmd)),
        ("set", SLOT_SCHEMA, "binding", to_gsettings(shortcut)),
    ):
        return f"Note: setting the GNOME shortcut failed -- {by_hand}"
    return f"Bound {human_shortcut(shortcut)} to run: {launcher_cmd}"


def remove_slot(current_keybindings: str) -> str:
    """The inverse of `append_slot()`: splice `SLOT_PATH` out of
    gsettings' `custom-keybindings` list value, keeping every other entry
    exactly as it was and in the same order.

    Picks the entry out by content (not by string position) so it works
    whether the slot is first, last, or in the middle of the list -- the
    same "splice, don't replace" care `append_slot()` already takes on the
    way in, per the ticket, is what keeps a shortcut the user bound by hand
    intact here.
    """
    if f"'{SLOT_PATH}'" not in current_keybindings:
        return current_keybindings
    remaining = [
        path for path in re.findall(r"'([^']*)'", current_keybindings) if path != SLOT_PATH
    ]
    if not remaining:
        return "@as []"
    return "[" + ", ".join(f"'{path}'" for path in remaining) + "]"


def unbind_gnome_shortcut() -> str:
    """Remove the Snipux GNOME custom-keybinding slot
    `bind_gnome_shortcut()` set up -- see `docs/gnome-shortcut.md` for
    what this undoes.

    Splices `SLOT_PATH` out of the `custom-keybindings` list (via
    `remove_slot()`) rather than resetting the whole list, so a shortcut
    the user bound by hand independently survives -- the same care
    `bind_gnome_shortcut()` takes on the way in, per the ticket. Also resets
    the slot's own schema (name/command/binding) so nothing about our entry
    lingers in dconf once it's no longer listed.

    Returns a one-line, human-readable report of what happened. Never
    raises: no `gsettings` (not GNOME), the schema being unreadable, or the
    shortcut simply never having been set are all normal, expected cases
    here, not errors.
    """
    if shutil.which("gsettings") is None:
        return "Note: gsettings not found -- nothing to remove for the Snipux shortcut."

    current = _read_keybindings()
    if current is None:
        return (
            "Note: could not read GNOME's custom-keybindings list -- cannot "
            "remove the Snipux shortcut automatically. See "
            "docs/gnome-shortcut.md to remove it by hand."
        )
    if f"'{SLOT_PATH}'" not in current:
        return "The Snipux shortcut was not set -- nothing to remove."

    if not _gsettings(
        ("set", MEDIA_KEYS_SCHEMA, "custom-keybindings", remove_slot(current)),
        ("reset-recursively", SLOT_SCHEMA),
    ):
        return (
            "Note: removing the GNOME shortcut failed. See "
            "docs/gnome-shortcut.md to remove it by hand."
        )
    return "Removed the Snipux shortcut."
