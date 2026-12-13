"""The global shortcuts, and what differs between them."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .. import config, handoff
from ..config import human_shortcut, same_shortcut
from ..i18n import tr

_GNOME_SLOTS = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings"


@dataclass(frozen=True)
class ShortcutAction:
    """Binding, unbinding and remembering are the same code for all of
    them; this is the part that is not."""

    name: str
    # What messages call it: "shortcut", "record shortcut".
    noun: str
    # What the key runs.
    flag: str
    # The byte the resident reads for it -- see `handoff`.
    request: bytes
    # What the user is told it is called -- `noun`, in their language.
    label: str
    # Between "-- <marker> begin" and "-- <marker> end" in a Hyprland
    # config. No marker is a prefix of another's line, so removing
    # one block can never take the other with it.
    hypr_marker: str
    hypr_label: str
    gnome_slot: str
    gnome_name: str
    # One there may be none of. It is never bound over a key something else
    # already has.
    optional: bool = True


SNIP = ShortcutAction(
    name="snip",
    noun="shortcut",
    label=tr("shortcut"),
    flag="--snip",
    request=handoff.SNIP_REQUEST,
    hypr_marker="snipux shortcut",
    hypr_label="Snipux snip",
    gnome_slot=f"{_GNOME_SLOTS}/snipux/",
    gnome_name="snipux",
    optional=False,
)
RECORD = ShortcutAction(
    name="record",
    noun="record shortcut",
    label=tr("record shortcut"),
    flag="--record",
    request=handoff.RECORD_REQUEST,
    hypr_marker="snipux record shortcut",
    hypr_label="Snipux record",
    gnome_slot=f"{_GNOME_SLOTS}/snipux-record/",
    gnome_name="snipux record",
)
HISTORY = ShortcutAction(
    name="history",
    noun="recents shortcut",
    label=tr("recents shortcut"),
    flag="--history",
    request=handoff.HISTORY_REQUEST,
    # As 1.7.0 wrote it: one with another name would be left behind.
    hypr_marker="snipux clothesline shortcut",
    hypr_label="Snipux recents",
    gnome_slot=f"{_GNOME_SLOTS}/snipux-history/",
    gnome_name="snipux recents",
)


def _tool(name: str, noun: str, label: str) -> ShortcutAction:
    """One of what Snipux does besides snipping."""
    flag = f"--{noun.removesuffix(' shortcut').replace(' ', '-')}"
    return ShortcutAction(
        name=name,
        noun=noun,
        label=label,
        flag=flag,
        request=handoff.TOOL_REQUESTS[name],
        hypr_marker=f"snipux {noun}",
        hypr_label=f"Snipux {noun.removesuffix(' shortcut')}",
        gnome_slot=f"{_GNOME_SLOTS}/snipux-{name}/",
        gnome_name=f"snipux {noun.removesuffix(' shortcut')}",
    )


TEXT = _tool("text", "copy text shortcut", tr("copy text shortcut"))
MEASURE = _tool("measure", "measure shortcut", tr("measure shortcut"))
STEPS = _tool("steps", "steps shortcut", tr("steps shortcut"))
DRAW = _tool("draw", "draw shortcut", tr("draw shortcut"))
# Its flag is `--save-replay`.
REPLAY = _tool("replay", "save replay shortcut", tr("save replay shortcut"))
TOOLS = (TEXT, MEASURE, STEPS, DRAW, REPLAY)

# In the order they are bound, so that a clash is the later one's to lose.
ACTIONS = (SNIP, RECORD, HISTORY, *TOOLS)


def bound_before(action: ShortcutAction) -> tuple[ShortcutAction, ...]:
    return ACTIONS[: ACTIONS.index(action)]


def bound_after(action: ShortcutAction) -> tuple[ShortcutAction, ...]:
    return ACTIONS[ACTIONS.index(action) + 1 :]


def load_action_shortcut(
    action: ShortcutAction, config_dir: Path | None = None
) -> str | None:
    """What is remembered for `action`; None is one that is off."""
    if action is SNIP:
        return config.load_shortcut(config_dir)
    return getattr(config, f"load_{action.name}_shortcut")(config_dir)


def already_the(shortcut: str, action: ShortcutAction) -> str:
    return tr(
        "{keys} is already the Snipux {shortcut}.",
        keys=human_shortcut(shortcut), shortcut=action.label,
    )


def shortcut_clash(
    shortcut: str, action: ShortcutAction, config_dir: Path | None = None
) -> str | None:
    """Why `shortcut` cannot be `action`'s: it belongs to a Snipux
    shortcut that is bound first. None when it does not.

    One key cannot mean both. GNOME would take the pair without a word and
    fire whichever it liked, and Windows would refuse the second with
    "already in use by another application", which is true and no help.
    """
    for other in bound_before(action):
        if same_shortcut(shortcut, load_action_shortcut(other, config_dir)):
            return already_the(shortcut, other)
    return None
