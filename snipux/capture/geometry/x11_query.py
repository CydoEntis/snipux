"""Short `xprop`/`xwininfo`/`wmctrl` queries, and reading what they print."""

from __future__ import annotations

import re
import subprocess


def run_x11_query(argv: list[str]) -> "str | None":
    """stdout of one short query, or None if it failed.

    Bounded by a timeout because it runs while a snip is opening, and a
    wedged X server should cost the Active window row, not the snip. The
    window lists run from mouseMoveEvent while Window mode is armed, on the
    UI thread, on every cache miss -- so without it an X server that stops
    answering wedges the pointer mid-drag rather than simply finding no
    windows. TimeoutExpired is a SubprocessError.
    """
    try:
        result = subprocess.run(
            argv, check=True, capture_output=True, text=True, timeout=2
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout


def xprop_field(output: str, name: str) -> "str | None":
    """The value after `NAME(TYPE) =` in `xprop` output, or None when the
    window does not set it (`xprop` prints `NAME:  not found.` for that).

    Anchored on the whole name and its type, so asking for `_NET_WM_STATE`
    cannot match a line that merely contains `_NET_WM_STATE_HIDDEN`.
    """
    match = re.search(
        rf"^{re.escape(name)}\([^)]*\)\s*=\s?(.*)$", output, re.MULTILINE
    )
    return None if match is None else match.group(1)


def xprop_extents(value: "str | None") -> "tuple[int, int, int, int]":
    """An extents property as `(left, right, top, bottom)` -- EWMH's order
    for both `_NET_FRAME_EXTENTS` and `_GTK_FRAME_EXTENTS` -- or zeros when
    the window does not set it."""
    numbers = re.findall(r"-?\d+", value or "")
    if len(numbers) != 4:
        return (0, 0, 0, 0)
    left, right, top, bottom = (int(number) for number in numbers)
    return left, right, top, bottom
