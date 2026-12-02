"""What a backdrop is like."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace

from .grounds import GROUNDS

# What `padding` and `rounding` go up to.
LIMIT = 100


@dataclass(frozen=True)
class Backdrop:
    ground: str = next(iter(GROUNDS))
    padding: int = 40
    rounding: int = 35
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
    return type(value) is int and 0 <= value <= LIMIT
