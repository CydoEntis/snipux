"""A view path as a filter of ffmpeg's."""

from __future__ import annotations

from .path import Move, ViewPath


def view_filter(views: ViewPath, fps: float) -> str:
    """After a filter that makes the frames come at `fps`: the one this is
    knows how many have, the one it is at counted, and not when."""
    first, moves = views.first, views.moves

    def edge(name: str) -> str:
        return _sum(
            getattr(first, name)(),
            [(move, getattr(move.after, name)() - getattr(move.before, name)())
             for move in moves],
            fps,
        )

    left, top, right, bottom = (edge(name) for name in ("left", "top", "right", "bottom"))
    corners = {
        "x0": left, "y0": top, "x1": right, "y1": top,
        "x2": left, "y2": bottom, "x3": right, "y3": bottom,
    }
    options = ":".join(f"{name}='{value}'" for name, value in corners.items())
    return (
        f"fps={fps:g}:start_time=0,"
        f"perspective={options}:interpolation=cubic:sense=source:eval=frame"
    )


def _sum(first: float, steps: list[tuple[Move, float]], fps: float) -> str:
    """Where it starts, and every move there has been since."""
    return f"{first:.2f}" + "".join(
        f"{by:+.2f}*(st(0,clip(((in-1)/{fps:g}-{move.start:.3f})/{move.end - move.start:.3f},0,1));"
        "ld(0)*ld(0)*(3-2*ld(0)))"
        for move, by in steps if abs(by) >= 0.005
    )
