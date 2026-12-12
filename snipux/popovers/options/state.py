"""What the options panel is showing: which rows, and what each holds."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Size:
    """A tool's one slider. `kind` says which of a style's or a mark's fields
    it moves; the numbers are what the slider reads, in whatever unit its
    window draws in (percent for a spotlight's dim). `drawn` is how many
    pixels wide one step of a highlighter's slider paints, for its preview."""

    kind: str
    label: str
    low: int
    high: int
    default: int
    drawn: float = 1.0

    def clamp(self, value: int) -> int:
        return max(self.low, min(value, self.high))


@dataclass(frozen=True)
class Palette:
    """The colours offered: `main` on the first row, `more` behind its +.
    Each is (hex, name), and 1-6 pick the first six of `main`."""

    main: tuple[tuple[str, str], ...]
    more: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Action:
    name: str
    label: str
    danger: bool = False
    enabled: bool = True


@dataclass(frozen=True)
class PopupState:
    """A row is shown only where its field says there is something in it:
    None, or empty, leaves it out."""

    tool: str = ""
    # The shapes offered to switch between; the one lit is `tool`.
    shapes: tuple[str, ...] = ()
    fill: str | None = None
    both_heads: bool | None = None
    dash: str | None = None
    # One of `moderow.CHOICES`' keys, with which of its choices is on.
    mode: str | None = None
    mode_value: str = ""
    font: str | None = None
    colour: str | None = None
    recent: tuple[str, ...] = ()
    stamp: str | None = None
    size: Size | None = None
    value: int = 0
    actions: tuple[Action, ...] = ()

    @property
    def has_shape_row(self) -> bool:
        return bool(self.shapes) or any(
            field is not None for field in (self.fill, self.both_heads, self.dash)
        )

    @property
    def is_empty(self) -> bool:
        return not self.has_shape_row and not any(
            (self.mode, self.font, self.colour, self.stamp, self.size, self.actions)
        )
