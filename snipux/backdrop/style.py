"""What a backdrop is like."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace

from .grounds import GROUNDS

# What `padding` and `rounding` go up to, in the picture's own pixels.
MOST_PADDING = 120
MOST_ROUNDING = 32
_MOST = {"padding": MOST_PADDING, "rounding": MOST_ROUNDING}


@dataclass(frozen=True)
class Backdrop:
    ground: str = "dusk"
    padding: int = 48
    rounding: int = 10
    shadow: bool = True

    def as_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(stored: object) -> Backdrop:
        """From what was written, as far as it makes sense."""
        backdrop = Backdrop()
        if not isinstance(stored, dict):
            return backdrop
        for field in fields(Backdrop):
            value = stored.get(field.name)
            if _is_sound(field.name, value):
                backdrop = replace(backdrop, **{field.name: value})
        return backdrop


def _is_sound(name: str, value: object) -> bool:
    if name == "ground":
        return isinstance(value, str) and value in GROUNDS
    if name == "shadow":
        return isinstance(value, bool)
    return type(value) is int and 0 <= value <= _MOST[name]
