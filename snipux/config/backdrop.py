"""The backdrop last put behind a picture."""

from __future__ import annotations

from pathlib import Path

from ..backdrop import Backdrop
from . import store


def load_backdrop(config_dir: Path | None = None) -> Backdrop:
    return Backdrop.from_dict(store.read(config_dir).get("backdrop"))


def save_backdrop(backdrop: Backdrop, config_dir: Path | None = None) -> bool:
    return store.write("backdrop", backdrop.as_dict(), config_dir)
