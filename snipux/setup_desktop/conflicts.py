"""Which GNOME settings already use a shortcut."""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import Iterator

from ..config import normalise_shortcut
from ..i18n import tr
from .actions import ACTIONS

MEDIA_KEYS_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
OUR_SLOTS = tuple(action.gnome_slot for action in ACTIONS)

# Schemas GNOME keeps its own keyboard shortcuts in. Not exhaustive by
# design -- these are the ones that hold the bindings a user is realistically
# about to collide with, and an unknown schema on some other desktop is a
# missing warning, not a crash.
_BINDING_SCHEMAS = (
    "org.gnome.shell.keybindings",
    "org.gnome.desktop.wm.keybindings",
    MEDIA_KEYS_SCHEMA,
    "org.gnome.mutter.keybindings",
)

# `gsettings list-recursively` prints "<schema> <key> <value>", where value is
# either a GVariant array of accelerators (['<Super>n'], @as []) or a bare
# quoted string. One line, three fields, the rest is the value.
_SETTING_LINE_RE = re.compile(r"^(\S+)\s+(\S+)\s+(.*)$")

# Human names for the GNOME settings people actually collide with. A key
# absent from here still reports as a conflict -- it just names the schema
# key instead of a sentence, which is worse copy but never a missed clash.
_CONFLICT_NAMES = {
    "screenshot": tr("GNOME's \u201cTake a screenshot\u201d"),
    # GNOME 42 and later keep Print Screen under these.
    "show-screenshot-ui": tr("GNOME's \u201cTake a screenshot\u201d"),
    "screenshot-window": tr("GNOME's \u201cScreenshot of a window\u201d"),
    "area-screenshot": tr("GNOME's \u201cScreenshot of an area\u201d"),
    "window-screenshot": tr("GNOME's \u201cScreenshot of a window\u201d"),
    "terminal": tr("GNOME's \u201cLaunch terminal\u201d"),
    "screensaver": tr("GNOME's \u201cLock screen\u201d"),
    "logout": tr("GNOME's \u201cLog out\u201d"),
    "toggle-overview": tr("GNOME's \u201cActivities overview\u201d"),
    "switch-to-workspace-left": tr("GNOME's \u201cWorkspace left\u201d"),
    "switch-to-workspace-right": tr("GNOME's \u201cWorkspace right\u201d"),
    "close": tr("GNOME's \u201cClose window\u201d"),
}


def find_shortcut_conflicts_named(
    shortcut: str, ignoring: tuple[str, ...] = OUR_SLOTS
) -> list[tuple[str, str]]:
    """Every GNOME setting already bound to `shortcut`, as (key, owner name).

    The check that would have saved the trouble this whole feature exists
    for: GNOME accepts a duplicate binding without a word and then fires
    whichever owner it likes, which from the losing application's side is
    indistinguishable from being broken.

    Compares *normalised* forms, so a binding GNOME stores as
    `<Primary><Alt>t` is recognised as the same thing the user just recorded
    as `Control+Alt+T`. The custom slots in `ignoring` are excluded:
    rebinding to what is already bound is not a conflict. Both of snipux's
    own, unless the caller is binding one of them and the other counts.

    Blind to anything that is not a GNOME setting: an application that grabs
    a key directly owns it just as effectively and cannot be seen from here,
    which is why the window never claims a key is *free*.
    """
    wanted = normalise_shortcut(shortcut)
    if wanted is None or shutil.which("gsettings") is None:
        return []
    return [*_schema_conflicts(wanted), *_custom_conflicts(wanted, ignoring)]


def _schema_conflicts(wanted: str) -> Iterator[tuple[str, str]]:
    for schema in _BINDING_SCHEMAS:
        for line in _gsettings_output("list-recursively", schema).splitlines():
            match = _SETTING_LINE_RE.match(line.strip())
            if match is None:
                continue
            _found_schema, key, value = match.groups()
            accelerators = re.findall(r"'([^']+)'", value)
            if any(normalise_shortcut(found) == wanted for found in accelerators):
                yield key, _CONFLICT_NAMES.get(key) or tr(
                    "bound to {setting}", setting=key.replace("-", " ")
                )


def _custom_conflicts(
    wanted: str, ignoring: tuple[str, ...]
) -> Iterator[tuple[str, str]]:
    """The custom-keybindings slots, which list-recursively does not reach:
    they live at paths, not in a fixed schema."""
    paths = re.findall(
        r"'([^']+)'", _gsettings_output("get", MEDIA_KEYS_SCHEMA, "custom-keybindings")
    )
    for path in paths:
        if path in ignoring:
            continue
        binding = _custom_keybinding_value(path, "binding")
        if binding and normalise_shortcut(binding) == wanted:
            label = _custom_keybinding_value(path, "name") or tr("another custom shortcut")
            yield path, tr("bound to \u201c{name}\u201d", name=label)


def _custom_keybinding_value(path: str, key: str) -> str:
    raw = _gsettings_output("get", f"{MEDIA_KEYS_SCHEMA}.custom-keybinding:{path}", key)
    return raw.strip().strip("'")


def _gsettings_output(*arguments: str) -> str:
    """What `gsettings` printed, or nothing where it could not be run."""
    try:
        return subprocess.run(
            ["gsettings", *arguments], capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return ""
