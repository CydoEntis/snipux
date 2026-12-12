"""What a drawer shows: a row of groups, each a frozen description the
drawer's widgets draw. No widgets here.

Every pick the drawer makes is `(key, value)` (`Drawer.picked`): the group's
`key` and what was chosen, or, for toggles and action buttons, the choice's
own `value` as the key.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Choice:
    """One button. `icon` is a rail glyph; a text button says `text`, in
    `font` (a label face) when there is one. `dash` and `fill` draw a line
    or a box glyph as it will be drawn."""

    value: str
    label: str
    icon: str = ""
    text: str = ""
    font: str = ""
    dash: str = ""
    fill: float = 0.0
    bold: bool = False
    enabled: bool = True
    # The key that does the same, for its tooltip.
    key: str = ""


@dataclass(frozen=True)
class Icons:
    """Glyph buttons, one of which (`current`) is lit; none, for actions."""

    key: str
    choices: tuple[Choice, ...]
    current: str | None = None


@dataclass(frozen=True)
class Segments:
    """Words on a dark track, one of which is lit. Each is `width` wide."""

    key: str
    choices: tuple[Choice, ...]
    current: str | None
    width: int


@dataclass(frozen=True)
class Toggles:
    """Words on a dark track, each on or off by itself: a pick is
    `(choice.value, not on)`."""

    choices: tuple[Choice, ...]
    on: tuple[str, ...] = ()


@dataclass(frozen=True)
class Colour:
    """The one colour button: what is in use, and the colours used lately."""

    colour: str
    recent: tuple[str, ...] = ()


@dataclass(frozen=True)
class Width:
    """A slider of how wide, with a preview drawn in `colour` and its value
    in pixels after it. `shown` is what the readout says, when that is not
    `value` (a highlighter's is wider than its setting)."""

    key: str
    label: str
    low: int
    high: int
    value: int
    colour: str
    shown: int | None = None


@dataclass(frozen=True)
class Slider:
    """A named slider, with `unit` after its value."""

    key: str
    label: str
    low: int
    high: int
    value: int
    unit: str = ""


@dataclass(frozen=True)
class Stepper:
    """− value +, a step at a time between `low` and `high`."""

    key: str
    label: str
    value: int
    low: int
    high: int
    less: Choice
    more: Choice
    step: int = 1


@dataclass(frozen=True)
class Button:
    """A button with a glyph and words that stays pressed while `on`."""

    key: str
    choice: Choice
    on: bool = False
    on_text: str = ""


@dataclass(frozen=True)
class Note:
    text: str


Group = Icons | Segments | Toggles | Colour | Width | Slider | Stepper | Button | Note
