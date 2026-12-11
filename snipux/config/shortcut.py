"""The snip shortcut: how one is spelled, whether it is usable, and the one
the user chose."""

from __future__ import annotations

import re
from pathlib import Path

from ..design import tokens
from ..i18n import tr
from . import store

# The canonical form everywhere in snipux is the design's readable one --
# "Control+Alt+S" -- not gsettings' "<Control><Alt>s". It is what Settings
# shows, what the config file stores, and what the conflict check compares,
# so there is one spelling to reason about; `to_gsettings` converts at the
# single point that actually talks to GNOME. Modifier order is fixed at
# Control, Alt, Shift, Super, because a permutation would quietly miss a
# real clash.
DEFAULT_SHORTCUT = tokens.SHORTCUT_DEFAULT
_MODIFIER_ORDER = ("Control", "Alt", "Shift", "Super")
# The one key that may be a shortcut with nothing held: nobody types with it,
# so taking it desktop-wide takes nothing away.
_BARE_KEYS = ("Print",)


def normalise_shortcut(shortcut: str) -> str | None:
    """Any accepted spelling -> the canonical `Control+Alt+S`, or None if it
    is not a shortcut at all.

    Accepts both the readable form and gsettings' angle-bracket one, so a
    binding set through GNOME Settings, typed on the command line, or
    recorded in our own window all normalise to the same string -- which is
    what makes the conflict check able to compare them.
    """
    if not shortcut or shortcut.strip() != shortcut or " " in shortcut:
        return None

    parts = re.findall(r"<([A-Za-z]+)>", shortcut)
    remainder = re.sub(r"<[A-Za-z]+>", "", shortcut)
    if not parts:
        # Readable form: split on "+", last field is the key.
        fields = shortcut.split("+")
        parts, remainder = fields[:-1], fields[-1]

    if not remainder or not re.fullmatch(r"[A-Za-z0-9_]+", remainder):
        return None

    seen = []
    for part in parts:
        canonical = {
            "control": "Control", "primary": "Control", "ctrl": "Control",
            "alt": "Alt", "shift": "Shift", "super": "Super", "meta": "Super",
        }.get(part.lower())
        if canonical is None:
            return None
        if canonical not in seen:
            seen.append(canonical)

    key = remainder.upper() if len(remainder) == 1 else remainder
    # Hyprland says PRINT, and GNOME takes no other capitals than these.
    if key.lower() == "print":
        key = "Print"
    ordered = [m for m in _MODIFIER_ORDER if m in seen]
    return "+".join(ordered + [key])


def validate_shortcut(shortcut: str) -> str | None:
    """None if `shortcut` is usable, else a one-line reason it isn't.

    Worth checking rather than passing straight to gsettings, which accepts
    any string at all and simply never fires a binding it cannot parse -- a
    silent failure indistinguishable from the app being broken, which is the
    whole reason this is configurable.
    """
    if not shortcut or shortcut.strip() != shortcut or " " in shortcut:
        return tr("a shortcut cannot be empty or contain spaces")
    normalised = normalise_shortcut(shortcut)
    if normalised is None:
        return tr(
            "'{shortcut}' is not a shortcut -- modifiers then a key, "
            "e.g. 'Control+Alt+S' or 'Super+Shift+X'",
            shortcut=shortcut,
        )
    if "+" not in normalised and normalised not in _BARE_KEYS:
        # A bare key would swallow that key desktop-wide.
        return tr(
            "'{shortcut}' needs at least one modifier, e.g. 'Control+Alt+S'", shortcut=shortcut
        )
    return None


def human_shortcut(shortcut: str) -> str:
    """The readable form, for messages. Already canonical in most cases."""
    return normalise_shortcut(shortcut) or shortcut


def same_shortcut(one: str | None, other: str | None) -> bool:
    """Whether two spellings are one combination. None is nobody's."""
    if one is None or other is None:
        return False
    normalised = normalise_shortcut(one)
    return normalised is not None and normalised == normalise_shortcut(other)


def load_shortcut(config_dir: Path | None = None) -> str:
    """The remembered shortcut, or `DEFAULT_SHORTCUT`.

    Every failure -- no file, unreadable file, malformed JSON, a value that
    would no longer validate -- falls back to the default rather than
    raising. A corrupt config must not be able to break `--setup`, which
    `install.sh` runs on every install.
    """
    stored = store.read(config_dir).get("shortcut")
    if not isinstance(stored, str) or validate_shortcut(stored) is not None:
        return DEFAULT_SHORTCUT
    return stored


def save_shortcut(shortcut: str, config_dir: Path | None = None) -> bool:
    """Remember `shortcut`. False (never an exception) if it can't be
    written: a read-only config directory is the caller's to report.

    Reads and rewrites the whole document rather than replacing it, so a
    future key added to this file isn't silently dropped by an old
    `--setup`.
    """
    return store.write("shortcut", shortcut, config_dir)
