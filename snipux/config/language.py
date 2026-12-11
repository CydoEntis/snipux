"""Which language snipux speaks."""

from __future__ import annotations

from pathlib import Path

from ..i18n.languages import LANGUAGES, SYSTEM
from . import store


def load_language(config_dir: Path | None = None) -> str:
    """One of `i18n.LANGUAGES`, or `SYSTEM` -- the default -- to follow the
    system's language. Read once, at start."""
    return store.read_choice("language", (SYSTEM, *LANGUAGES), SYSTEM, config_dir)


def save_language(language: str, config_dir: Path | None = None) -> bool:
    return store.write("language", language, config_dir)
