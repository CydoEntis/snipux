"""Reading a tool's arguments, each failure a sentence naming the argument.

A model fills these in from the schema, and gets most of them right; what it
gets wrong it needs to hear about in words it can correct, not a traceback.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF

from ..toolbox import ToolError


def number(arguments: dict, name: str, default: float | None = None) -> float | None:
    value = arguments.get(name, default)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolError(f"'{name}' must be a number, not {value!r}.")
    return float(value)


def whole_number(
    arguments: dict, name: str, default: int | None, low: int, high: int
) -> int | None:
    value = arguments.get(name, default)
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ToolError(f"'{name}' must be a whole number from {low} to {high}, not {value!r}.")
    return value


def flag(arguments: dict, name: str, default: bool) -> bool:
    value = arguments.get(name, default)
    if not isinstance(value, bool):
        raise ToolError(f"'{name}' must be true or false, not {value!r}.")
    return value


def text(arguments: dict, name: str, default: str | None = None) -> str | None:
    value = arguments.get(name, default)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ToolError(f"'{name}' must be a string, not {value!r}.")
    return value


def choice(arguments: dict, name: str, default: str, allowed) -> str:
    value = arguments.get(name, default)
    if value not in allowed:
        raise ToolError(f"'{name}' must be one of {', '.join(allowed)}, not {value!r}.")
    return value


def point(value: object, name: str) -> QPointF:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 2
        or not all(isinstance(each, (int, float)) and not isinstance(each, bool) for each in value)
    ):
        raise ToolError(f"'{name}' must be a point, [x, y], not {value!r}.")
    return QPointF(float(value[0]), float(value[1]))


def rect(value: object, name: str) -> QRectF:
    """`{x, y, width, height}`, with a width and height above nothing. `name`
    is how a sentence should name it: "region", "it"."""
    if not isinstance(value, dict):
        raise ToolError(f"{name} must be an object with x, y, width and height.")
    x, y, width, height = (number(value, key) for key in ("x", "y", "width", "height"))
    if None in (x, y, width, height):
        raise ToolError(f"{name} needs all of x, y, width and height.")
    if width <= 0 or height <= 0:
        raise ToolError(f"{name} must have a width and height above 0.")
    return QRectF(x, y, width, height)


def existing_file(arguments: dict, name: str) -> Path:
    value = text(arguments, name)
    if not value:
        raise ToolError(f"'{name}' must be the path of a file.")
    path = Path(value).expanduser()
    if not path.is_file():
        raise ToolError(f"There is no file at {path}.")
    return path.resolve()


RECT_SCHEMA = {
    "type": "object",
    "properties": {
        "x": {"type": "number"},
        "y": {"type": "number"},
        "width": {"type": "number", "exclusiveMinimum": 0},
        "height": {"type": "number", "exclusiveMinimum": 0},
    },
    "required": ["x", "y", "width", "height"],
    "additionalProperties": False,
}

POINT_SCHEMA = {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
