"""The backdrop last put behind a picture."""

from __future__ import annotations

from pathlib import Path

from ..backdrop import Backdrop
from . import store


def load_backdrop(config_dir: Path | None = None) -> Backdrop:
    return Backdrop.from_dict(store.read(config_dir).get("backdrop"))


def save_backdrop(backdrop: Backdrop, config_dir: Path | None = None) -> bool:
    return store.write("backdrop", backdrop.as_dict(), config_dir)


def load_backdrop_always(config_dir: Path | None = None) -> bool:
    """Whether a new capture opens in the editor already on its backdrop."""
    return store.read(config_dir).get("backdrop_always") is True


def save_backdrop_always(always: bool, config_dir: Path | None = None) -> bool:
    return store.write("backdrop_always", bool(always), config_dir)
