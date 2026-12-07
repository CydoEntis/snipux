"""The shortcuts as GNOME custom keybindings, each in a slot of its own."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from ..config import human_shortcut, normalise_shortcut
from ..i18n import tr
from .actions import SNIP, ShortcutAction, bound_after, load_action_shortcut
from .conflicts import MEDIA_KEYS_SCHEMA, find_shortcut_conflicts_named
from .launcher import shell_argument
from .reports import NOTE, Bound

# The snip shortcut's own, by name.
SLOT_PATH = SNIP.gnome_slot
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


def append_slot(current_keybindings: str, slot_path: str = SLOT_PATH) -> str:
    """Splice `slot_path` into gsettings' `custom-keybindings` list value,
    keeping whatever was already there.

    `current_keybindings` is a GVariant array-of-strings rendered as text,
    e.g. `"@as []"` (empty) or `"['/path/a/', '/path/b/']"`. Reusing the
    existing slot (rather than adding a second one) when it's already
    present is what makes running `--setup` twice safe; splicing rather
    than replacing is what keeps a shortcut the user bound by hand.
    """
    if f"'{slot_path}'" in current_keybindings:
        return current_keybindings
    if current_keybindings == "@as []":
        return f"['{slot_path}']"
    return current_keybindings.rstrip().rstrip("]") + f", '{slot_path}']"


def _slot_schema(action: ShortcutAction) -> str:
    return f"{MEDIA_KEYS_SCHEMA}.custom-keybinding:{action.gnome_slot}"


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


def bind_gnome_shortcut(
    exec_path: Path, shortcut: str | None = None, *, action: ShortcutAction = SNIP
) -> str:
    """Bind `shortcut` to `exec_path --snip` (or whatever `action` runs) via GNOME's custom-keybindings mechanism, the same slot
    `packaging/install.sh` used to set up by hand -- see
    `docs/gnome-shortcut.md` for what this does and how to undo it.

    `shortcut` defaults to whatever is remembered, which is
    what keeps a user's own choice from being stomped back to
    `DEFAULT_SHORTCUT` by the `--setup` that every `install.sh` run
    performs.

    Returns a one-line, human-readable report of what happened. Never
    raises: no `gsettings` (not GNOME) or the schema being unreadable is a
    normal, expected case here, not an error.
    """
    if shortcut is None:
        shortcut = load_action_shortcut(action)
    if shortcut is None:
        return unbind_gnome_shortcut(action=action)
    by_hand = _by_hand(shortcut)
    if shutil.which("gsettings") is None:
        return NOTE + tr("gsettings not found -- {by_hand}", by_hand=by_hand)
    current = _read_keybindings()
    if current is None:
        return NOTE + tr(
            "could not read GNOME's custom-keybindings list -- {by_hand}", by_hand=by_hand
        )
    refusal = _refusal(shortcut, action)
    if refusal is not None:
        return refusal

    launcher_cmd = f"{shell_argument(exec_path)} {action.flag}"
    slot_schema = _slot_schema(action)
    if not _gsettings(
        ("set", MEDIA_KEYS_SCHEMA, "custom-keybindings", append_slot(current, action.gnome_slot)),
        ("set", slot_schema, "name", action.gnome_name),
        ("set", slot_schema, "command", _gsettings_string(launcher_cmd)),
        ("set", slot_schema, "binding", to_gsettings(shortcut)),
    ):
        return NOTE + tr(
            "setting the GNOME {shortcut} failed -- {by_hand}",
            shortcut=action.label, by_hand=by_hand,
        )
    return Bound(tr(
        "Bound {keys} to run: {command}", keys=human_shortcut(shortcut), command=launcher_cmd
    ))


def _by_hand(shortcut: str) -> str:
    return tr(
        "cannot bind {keys} automatically. "
        "See docs/gnome-shortcut.md to bind it by hand.",
        keys=human_shortcut(shortcut),
    )


def _refusal(shortcut: str, action: ShortcutAction) -> str | None:
    """Why an optional shortcut may not have `shortcut`, or None.

    GNOME takes a second owner for a combination without a word and then
    fires whichever it likes. The snip shortcut has always been bound
    regardless, with Settings' banner as the warning; one that nobody may
    have asked for by name does not get to take a key from whatever holds it.
    Snipux's own later shortcuts are about to be bound again, so what they
    hold now does not count.
    """
    if not action.optional:
        return None
    ours = tuple(one.gnome_slot for one in (action, *bound_after(action)))
    conflicts = find_shortcut_conflicts_named(shortcut, ignoring=ours)
    if not conflicts:
        return None
    return tr(
        "{keys} is already {holder}; "
        "Snipux left it unchanged and the {shortcut} was not bound.",
        keys=human_shortcut(shortcut), holder=conflicts[0][1], shortcut=action.label,
    )


def gnome_shortcut_is_set(action: ShortcutAction) -> bool:
    """Whether `action` has its slot in GNOME's list."""
    if shutil.which("gsettings") is None:
        return False
    return f"'{action.gnome_slot}'" in (_read_keybindings() or "")


def remove_slot(current_keybindings: str, slot_path: str = SLOT_PATH) -> str:
    """The inverse of `append_slot()`: splice `slot_path` out of
    gsettings' `custom-keybindings` list value, keeping every other entry
    exactly as it was and in the same order.

    Picks the entry out by content (not by string position) so it works
    whether the slot is first, last, or in the middle of the list -- the
    same "splice, don't replace" care `append_slot()` already takes on the
    way in, per the ticket, is what keeps a shortcut the user bound by hand
    intact here.
    """
    if f"'{slot_path}'" not in current_keybindings:
        return current_keybindings
    remaining = [
        path for path in re.findall(r"'([^']*)'", current_keybindings) if path != slot_path
    ]
    if not remaining:
        return "@as []"
    return "[" + ", ".join(f"'{path}'" for path in remaining) + "]"


def unbind_gnome_shortcut(*, action: ShortcutAction = SNIP) -> str:
    """Remove the GNOME custom-keybinding slot of `action`'s that
    `bind_gnome_shortcut()` set up -- see `docs/gnome-shortcut.md` for
    what this undoes.

    Splices the slot out of the `custom-keybindings` list (via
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
        return NOTE + tr(
            "gsettings not found -- nothing to remove for the Snipux {shortcut}.",
            shortcut=action.label,
        )

    current = _read_keybindings()
    if current is None:
        return NOTE + tr(
            "could not read GNOME's custom-keybindings list -- cannot "
            "remove the Snipux {shortcut} automatically. See "
            "docs/gnome-shortcut.md to remove it by hand.",
            shortcut=action.label,
        )
    if f"'{action.gnome_slot}'" not in current:
        return tr("The Snipux {shortcut} was not set -- nothing to remove.", shortcut=action.label)

    if not _gsettings(
        ("set", MEDIA_KEYS_SCHEMA, "custom-keybindings", remove_slot(current, action.gnome_slot)),
        ("reset-recursively", _slot_schema(action)),
    ):
        return NOTE + tr(
            "removing the GNOME {shortcut} failed. See "
            "docs/gnome-shortcut.md to remove it by hand.",
            shortcut=action.label,
        )
    return tr("Removed the Snipux {shortcut}.", shortcut=action.label)
