"""Dragging an effect: all of it, or one of its ends."""

from __future__ import annotations

from ...design import tokens
from ..speed import Stretch
from ..trim import TrimState

_M = tokens.PlayerMetric


def moved(
    span: tuple[float, float], grip: str, seconds: float, held: float,
    bounds: tuple[float, float], least: float,
) -> tuple[float, float]:
    """`span` with `grip` ("in", "out" or "move") taken to `seconds`, inside
    `bounds`. `held` is how far after its start a move took hold of it."""
    start, end = span
    low, high = bounds
    if grip == "in":
        return max(low, min(seconds, end - least)), end
    if grip == "out":
        return start, min(high, max(seconds, start + least))
    length = end - start
    start = max(low, min(seconds - held, high - length))
    return start, start + length


def move_trims(
    trim: TrimState, kind: str, index: int, grip: str, seconds: float, held: float
) -> tuple[float, float] | None:
    """Move cut or stretch number `index`, to a whole frame and clear of its
    neighbours. Its span now, or None where it stayed: a cut that far would
    leave next to nothing of the recording."""
    items = trim.cuts if kind == "cut" else trim.stretches
    frame = 1 / trim.fps
    seconds = round(seconds * trim.fps) / trim.fps
    held = round(held * trim.fps) / trim.fps
    before = items[index]
    low = _ends(items[index - 1])[1] + frame if index else 0.0
    following = items[index + 1:index + 2]
    high = _ends(following[0])[0] - frame if following else trim.duration
    start, end = moved(_ends(before), grip, seconds, held, (low, high), frame)
    items[index] = (start, end) if kind == "cut" else Stretch(start, end, before.times)
    if kind == "cut" and trim.kept < _M.MIN_RANGE_S:
        items[index] = before
        return None
    return start, end


def _ends(item) -> tuple[float, float]:
    return (item.start, item.end) if isinstance(item, Stretch) else item
