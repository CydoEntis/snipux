"""What the windows and the bar over a snip show, and where that bar goes."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from ..design import tokens
from . import store


def load_hints_enabled(config_dir: Path | None = None) -> bool:
    """Whether the overlay's top hint HUD (SNX-46) is shown from the start
    of a session.

    Off unless explicitly turned back on -- SNX-65 turned it off by
    default, and this is the one place that default can be reversed for
    good, rather than reaching for the overlay's own `?` escape hatch
    every single session.
    """
    return store.read(config_dir).get("hints_enabled") is True


def save_hints_enabled(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("hints_enabled", bool(enabled), config_dir)


def load_confirmations(config_dir: Path | None = None) -> bool:
    """Whether "Copied" and "Saved" are said in a notification. On unless
    switched off. Errors and warnings are said either way."""
    return store.read(config_dir).get("confirmations") is not False


def save_confirmations(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("confirmations", bool(enabled), config_dir)


# Where on the monitor the result card goes, the default first.
CARD_CORNERS = (
    "bottom_right", "bottom_left", "top_right", "top_left", "bottom_centre", "top_centre",
)


def load_card_corner(config_dir: Path | None = None) -> str:
    """Which of `CARD_CORNERS` the card that confirms a capture shows in."""
    stored = store.read(config_dir).get("card_corner")
    return stored if stored in CARD_CORNERS else CARD_CORNERS[0]


def save_card_corner(corner: str, config_dir: Path | None = None) -> bool:
    return store.write("card_corner", corner, config_dir)


# Where the label naming the capture mode sits by the selection, the default
# first.
MODE_BADGE_SPOTS = ("top_left", "top_centre", "bottom_left", "bottom_right", "off")


def load_mode_badge(config_dir: Path | None = None) -> str:
    """Which of `MODE_BADGE_SPOTS` the capture mode is shown at."""
    stored = store.read(config_dir).get("mode_badge")
    return stored if stored in MODE_BADGE_SPOTS else MODE_BADGE_SPOTS[0]


def save_mode_badge(spot: str, config_dir: Path | None = None) -> bool:
    return store.write("mode_badge", spot, config_dir)


def load_editor_sidebar(config_dir: Path | None = None) -> bool:
    """Whether the editor window shows its list of files. On unless the
    user has hidden it."""
    return store.read(config_dir).get("editor_sidebar") is not False


def save_editor_sidebar(shown: bool, config_dir: Path | None = None) -> bool:
    return store.write("editor_sidebar", bool(shown), config_dir)


def load_editor_timeline_height(config_dir: Path | None = None) -> int | None:
    """How tall the video editor's rows of tracks are kept, in logical
    pixels, after a drag of the divider over them; None for all of them."""
    stored = store.read(config_dir).get("editor_timeline_height")
    if isinstance(stored, bool) or not isinstance(stored, int) or stored <= 0:
        return None
    return stored


def save_editor_timeline_height(height: int | None, config_dir: Path | None = None) -> bool:
    return store.write(
        "editor_timeline_height", None if height is None else int(height), config_dir
    )


def load_editor_grid(config_dir: Path | None = None) -> bool:
    """Whether the editor's list of files is a grid of pictures."""
    return store.read(config_dir).get("editor_grid") is True


def save_editor_grid(grid: bool, config_dir: Path | None = None) -> bool:
    return store.write("editor_grid", bool(grid), config_dir)


def load_accent(config_dir: Path | None = None) -> str:
    """Which of `tokens.ACCENTS` everything Snipux shows is picked out in."""
    stored = store.read(config_dir).get("accent")
    known = [name for name, _label, _colour in tokens.ACCENTS]
    return stored if stored in known else tokens.ACCENT_DEFAULT


def save_accent(name: str, config_dir: Path | None = None) -> bool:
    return store.write("accent", name, config_dir)


def load_recents_style(config_dir: Path | None = None) -> str:
    """Which of `tokens.RECENTS_STYLES` what was copied and saved is shown as."""
    stored = store.read(config_dir).get("recents_style")
    known = [value for value, _label, _note in tokens.RECENTS_STYLES]
    return stored if stored in known else tokens.RECENTS_STYLE_DEFAULT


def save_recents_style(style: str, config_dir: Path | None = None) -> bool:
    return store.write("recents_style", style, config_dir)


# Which monitor a remembered bar position is on, named relative to the
# selection rather than by any monitor's own name or index: the selection's
# own monitor, or the other one the bar is sent to when that one leaves it no
# room (`overlay.other_screens_nearest_first`). Monitors are renumbered and
# unplugged between snips; "the other one" still means something afterwards.
BAR_ON_OWN_MONITOR = "own"
BAR_ON_OTHER_MONITOR = "other"
_BAR_MONITORS = (BAR_ON_OWN_MONITOR, BAR_ON_OTHER_MONITOR)


class BarPosition(NamedTuple):
    """Where the user last dragged the stills bar when a selection left it
    no room (#50).

    `monitor` is `BAR_ON_OWN_MONITOR` or `BAR_ON_OTHER_MONITOR`. `spot` is
    two fractions, `(x, y)`, each from 0 to 1 (`overlay.FloatingBar.spot`):
    how far along the room the bar can travel it sits, across and down,
    inside that monitor's usable area. Not pixels in any space.
    """

    monitor: str
    spot: tuple[float, float]


def load_bar_position(config_dir: Path | None = None) -> BarPosition | None:
    """Where the stills bar goes when a selection leaves it no room above or
    below -- where the user last dragged it to in that case (#50) -- or None
    to place it automatically.

    Stored as `{"monitor": "own" | "other", "spot": [x, y]}`; see
    `BarPosition`. The spot is a fraction of the room rather than pixels
    because a monitor unplugged, a resolution changed or a dock added since
    leaves a pixel position off the screen or under the dock, where a
    fraction of the room still names a place on any monitor: (1, 1) is the
    bottom-right corner of every one of them.

    The first form was a bare `[x, y]`, written before the bar could be sent
    to another monitor. It reads as a place on the selection's own monitor,
    because that is the only monitor the drag that wrote it could have been
    on.

    Anything the document cannot be trusted to mean is None, never an
    exception: a hand-edited or truncated entry must leave the bar placed
    automatically, never fail the capture that reads it. A monitor that is
    neither name is one of those, and so is a fraction outside 0..1, since a
    save never writes one. So are NaN and infinity, which Python's `json`
    reads without complaint and which fail the range check, and `bool`,
    which is an `int` subclass.
    """
    stored = store.read(config_dir).get("bar_position")
    if isinstance(stored, list):
        monitor, spot = BAR_ON_OWN_MONITOR, stored
    elif isinstance(stored, dict):
        monitor, spot = stored.get("monitor"), stored.get("spot")
    else:
        return None
    if not isinstance(monitor, str) or monitor not in _BAR_MONITORS:
        return None
    if not isinstance(spot, list) or len(spot) != 2:
        return None
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in spot):
        return None
    x, y = (float(value) for value in spot)
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        return None
    return BarPosition(monitor, (x, y))


def save_bar_position(position: BarPosition, config_dir: Path | None = None) -> bool:
    """Remember `position`, as `load_bar_position` describes it, with its
    spot clamped into 0..1 so what is written always reads back.

    Always the current form, never the bare `[x, y]` an older build wrote.

    Raises ValueError for a monitor that is neither name: that is a caller's
    mistake rather than something a user could have typed, and writing it
    would only be read back as automatic placement.
    """
    monitor, spot = position
    if monitor not in _BAR_MONITORS:
        raise ValueError(f"bar monitor must be one of {_BAR_MONITORS}, not {monitor!r}")
    x, y = (max(0.0, min(float(value), 1.0)) for value in spot)
    return store.write("bar_position", {"monitor": monitor, "spot": [x, y]}, config_dir)
