"""The timeline of a recording: what is on it, and dragging it.

The page says times, never pixels: it draws a timeline of its own, and the
rail's is as wide as Qt made it.
"""

from __future__ import annotations

from ...i18n import tr
from .drawing import answers, draws

_RAIL = "player.rail.rail.TimelineRail"
# The rail's names for the two ends of anything.
_GRIPS = {"start": "in", "end": "out", "move": "move"}


@draws(_RAIL)
def rail(widget, mirror) -> dict:
    from ...player.rail.metrics import FILM_CELLS

    state, effects = widget.state, widget.effects
    mirror.live(widget, position=round(state.position, 3))
    return {
        "kind": "timeline", "duration": state.duration, "start": state.start, "end": state.end,
        "least": 1 / state.fps, "cuts": [list(cut) for cut in state.cuts],
        "frames": [
            _frame(widget.film.thumbnails.get(cell), mirror) for cell in range(FILM_CELLS)
        ],
        "marking": _marking(widget), "names": [tr("Video"), tr("Effects")],
        "effects": [_effect(*each) for each in _named(widget).items()],
        "selected": _selected(widget), "coming": _coming(effects.drop), "hint": effects.hint,
        "add": mirror.node(_headers(widget).add_button), "sounds": _sounds(widget, mirror),
    }


def _headers(widget):
    """The names beside the rows, and their buttons."""
    return widget.parentWidget().findChild(_named_class("TrackHeaders"))


def _named_class(name: str) -> type:
    from ...player.timeline import headers

    return getattr(headers, name)


def _frame(thumbnail, mirror) -> str | None:
    return mirror.pictures.add(thumbnail) if thumbnail is not None else None


def _marking(widget) -> dict | None:
    if widget.pending_cut is not None:
        return {"from": widget.pending_cut, "tone": "cut"}
    if widget.pending_stretch is not None:
        return {"from": widget.pending_stretch, "tone": "change"}
    return None


# -- effects -----------------------------------------------------------------


def _named(widget) -> dict:
    """Each effect by a name that stays while it is dragged, which makes it
    another one every time."""
    return {f"effect-{index}": each for index, each in enumerate(widget.effects.segments)}


def _effect(name: str, segment) -> dict:
    from ...player.effects.kinds import kind_of

    return {
        "id": name, "label": segment.label, "colour": kind_of(segment.kind).colour,
        "start": segment.start, "end": segment.end,
    }


def _coming(drop) -> dict | None:
    from ...player.effects.kinds import kind_of

    if drop is None:
        return None
    kind = kind_of(drop[0])
    return {"label": kind.label, "color": kind.colour, "start": drop[1], "end": drop[2]}


def _selected(widget) -> str | None:
    if widget.sounds.selected is not None:
        return widget.sounds.selected.kind
    selected = widget.effects.selected
    return next((name for name, each in _named(widget).items() if each == selected), None)


# -- sounds ------------------------------------------------------------------


def _sounds(widget, mirror) -> list[dict]:
    tracks = widget.sounds.ordered()
    if tracks:
        buttons = _headers(widget)._track_buttons
        return [
            _sound(track, widget.sounds.peaks, pair, mirror)
            for track, pair in zip(tracks, buttons)
        ]
    if not widget.geo.has_audio:
        return []
    return [{
        "id": "audio", "name": tr("Audio"), "whole": True, "fixed": True, "shift": 0,
        "heard": not widget.film.muted, "peaks": _rounded(widget.film.peaks),
        "buttons": mirror.nodes([_headers(widget).mute_button]),
    }]


def _sound(track, peaks: dict, buttons: tuple, mirror) -> dict:
    from ...player.rail.tracksrow import TINT

    link, mute = mirror.nodes(buttons)
    return {
        "id": track.kind, "name": {"mic": tr("Mic"), "system": tr("System audio")}[track.kind],
        "colour": TINT[track.kind], "start": track.start, "end": track.end,
        "shift": track.shift, "fixed": track.linked, "heard": track.heard,
        "peaks": [] if track.deleted else _rounded(peaks.get(track.kind, [])),
        "buttons": [{**link, "on": track.linked}, mute],
    }


def _rounded(peaks: list[float]) -> list[float]:
    return [round(peak, 2) for peak in peaks]


# -- dragging ----------------------------------------------------------------


@answers("seek", _RAIL)
def seek(widget, seconds: float) -> None:
    widget.take("now")
    widget.drag_to_time(seconds)
    widget.end_drag()


@answers("take", _RAIL)
def take(widget, value: list) -> None:
    """Hold of `part` of a clip, or of an end of what is kept."""
    name, part = value
    effect = _named(widget).get(name)
    if effect is not None:
        widget.take_effect(effect, _GRIPS[part], getattr(effect, "end" if part == "end" else "start"))
        return
    track = next((each for each in widget.sounds.ordered() if each.kind == name), None)
    if track is not None:
        widget.take_track(track, "select" if track.linked else _GRIPS[part], track.start)
    elif name is None:
        widget.take(_GRIPS[part])


@answers("drag", _RAIL)
def drag(widget, seconds: float) -> None:
    widget.drag_to_time(seconds)


@answers("drop", _RAIL)
def drop(widget, _value) -> None:
    widget.end_drag()
