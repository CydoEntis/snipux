"""What the user pinned in Recents: `pinned.json` beside `config.json`, and in
`pinned/` the captures that are nowhere else.

A pin is the one case where something only copied is written to disk, because
the user asked for it to be kept.
"""

from __future__ import annotations

import datetime
from dataclasses import asdict, dataclass
from pathlib import Path

from . import store

# What a pin is of: a file of the user's, or one of the three things that can
# be copied without being saved anywhere.
FILE, IMAGE, TEXT, VIDEO = "path", "image", "text", "video"
_KINDS = (FILE, IMAGE, TEXT, VIDEO)


@dataclass(frozen=True)
class Pin:
    """`file` is the user's own path for `FILE`, and a name inside `pinned/`
    for `IMAGE` and `VIDEO`. `at` is when it was taken, ISO format."""

    id: str
    kind: str
    at: str
    file: str = ""
    text: str = ""
    window: str = ""
    duration: str = ""
    width: int = 0
    height: int = 0

    @property
    def taken_at(self) -> datetime.datetime:
        try:
            return datetime.datetime.fromisoformat(self.at)
        except ValueError:
            return datetime.datetime.min


def pins_path(config_dir: Path | None = None) -> Path:
    return (config_dir or store.default_config_dir()) / "pinned.json"


def pinned_dir(config_dir: Path | None = None) -> Path:
    return (config_dir or store.default_config_dir()) / "pinned"


def load_pins(config_dir: Path | None = None) -> list[Pin]:
    """Every pin that makes sense; one edited into nonsense is left out."""
    stored = store.read_document(pins_path(config_dir)).get("pins")
    if not isinstance(stored, list):
        return []
    return [pin for pin in map(_pin_from, stored) if pin is not None]


def save_pins(pins: list[Pin], config_dir: Path | None = None) -> bool:
    document = {"pins": [asdict(pin) for pin in pins]}
    return store.write_document(pins_path(config_dir), document)


def pinned_paths(config_dir: Path | None = None) -> set[Path]:
    """The user's own files that are pinned."""
    return {Path(pin.file) for pin in load_pins(config_dir) if pin.kind == FILE}


def _pin_from(stored: object) -> Pin | None:
    if not isinstance(stored, dict) or stored.get("kind") not in _KINDS:
        return None
    fields = {
        name: stored[name]
        for name, kind in Pin.__annotations__.items()
        if type(stored.get(name)).__name__ == kind
    }
    try:
        pin = Pin(**fields)
    except TypeError:
        return None
    return pin if _holds_something(pin) else None


def _holds_something(pin: Pin) -> bool:
    if pin.kind == TEXT:
        return bool(pin.text)
    if pin.kind == FILE:
        return bool(pin.file)
    # Never a path: it must not reach outside the folder of pins.
    return pin.file not in ("", ".", "..") and Path(pin.file).name == pin.file
