"""What the pop-up is showing: which rows, and what each holds."""

from __future__ import annotations

from dataclasses import dataclass

from .spec import Size


@dataclass(frozen=True)
class Action:
    name: str
    label: str
    danger: bool = False
    enabled: bool = True


@dataclass(frozen=True)
class PopupState:
    """A row is shown only where its field says there is something in it."""

    tool: str = ""
    shape: str | None = None
    fill: str = "outline"
    both_heads: bool = False
    # "hide" or "text", with which of its choices is on.
    mode: str | None = None
    mode_value: str = ""
    colour: str | None = None
    recent: tuple[str, ...] = ()
    stamp: str | None = None
    size: Size | None = None
    value: int = 0
    actions: tuple[Action, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not any(
            (self.shape, self.mode, self.colour, self.stamp, self.size, self.actions)
        )
