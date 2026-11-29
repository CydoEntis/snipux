"""The two global shortcuts, and what differs between them."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .. import handoff
from ..config import (
    human_shortcut,
    load_record_shortcut,
    load_shortcut,
    same_shortcut,
)

_GNOME_SLOTS = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings"


@dataclass(frozen=True)
class ShortcutAction:
    """Binding, unbinding and remembering are the same code for both
    shortcuts; this is the part that is not."""

    name: str
    # What messages call it: "shortcut", "record shortcut".
    noun: str
    # What the key runs.
    flag: str
    # The byte the resident reads for it -- see `handoff`.
    request: bytes
    # Between "-- <marker> begin" and "-- <marker> end" in a Hyprland
    # config. Neither marker is a prefix of the other's line, so removing
    # one block can never take the other with it.
    hypr_marker: str
    hypr_label: str
    gnome_slot: str
    gnome_name: str


SNIP = ShortcutAction(
    name="snip",
    noun="shortcut",
    flag="--snip",
    request=handoff.SNIP_REQUEST,
    hypr_marker="snipux shortcut",
    hypr_label="Snipux snip",
    gnome_slot=f"{_GNOME_SLOTS}/snipux/",
    gnome_name="snipux",
)
RECORD = ShortcutAction(
    name="record",
    noun="record shortcut",
    flag="--record",
    request=handoff.RECORD_REQUEST,
    hypr_marker="snipux record shortcut",
    hypr_label="Snipux record",
    gnome_slot=f"{_GNOME_SLOTS}/snipux-record/",
    gnome_name="snipux record",
)


def load_action_shortcut(
    action: ShortcutAction, config_dir: Path | None = None
) -> str | None:
    """What is remembered for `action`; None is a record shortcut that is off."""
    if action is RECORD:
        return load_record_shortcut(config_dir)
    return load_shortcut(config_dir)


def already_the(shortcut: str, action: ShortcutAction) -> str:
    return f"{human_shortcut(shortcut)} is already the Snipux {action.noun}."


def shortcut_clash(
    shortcut: str, action: ShortcutAction, config_dir: Path | None = None
) -> str | None:
    """Why `shortcut` cannot be `action`'s: it is the other Snipux
    shortcut. None when it is not.

    One key cannot mean both. GNOME would take the pair without a word and
    fire whichever it liked, and Windows would refuse the second with
    "already in use by another application", which is true and no help.
    """
    other = RECORD if action is SNIP else SNIP
    if not same_shortcut(shortcut, load_action_shortcut(other, config_dir)):
        return None
    return already_the(shortcut, other)
