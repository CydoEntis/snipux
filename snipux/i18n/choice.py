"""Which language the setting and the system ask for."""

from __future__ import annotations

import sys
from pathlib import Path

from .catalog import language
from .languages import SYSTEM, language_for_locale


def decide_language() -> str:
    """Settle the language for this process, unless something already has.

    The app calls this before importing anything else of its own, so the
    setting is what decides. `config` comes in first, on purpose: it
    imports `design.tokens`, which translates as it loads, and so asks for
    the language while `config` is still loading -- which `first_language`
    can answer from the setting, because the one module it needs is
    `config.language`, which needs nothing else of `config`.
    """
    import snipux.config  # noqa: F401

    return language()


def first_language() -> str:
    """What the first text translated settles on when nothing decided first:
    the setting if `config` is loading or loaded, else the system's.

    Not importing `config` from here is deliberate. When the first text is
    one of `design.tokens`' own, that import would load a `config` that
    wants tokens' values before tokens has them, and fail. Only something
    other than the app -- a script, a tool -- gets that far without
    `decide_language`, and the system's language is a fair answer there.
    """
    if "snipux.config" in sys.modules:
        return chosen_language()
    return system_language()


def chosen_language(config_dir: Path | None = None) -> str:
    """The language the setting names, or the system's when it says to
    follow the system."""
    # Here, not at the top: `config` imports `design.tokens`, which
    # translates as it is imported, which is what asks this.
    from ..config.language import load_language

    stored = load_language(config_dir)
    return system_language() if stored == SYSTEM else stored


def system_language() -> str:
    """The system's language if snipux speaks it, otherwise English."""
    from PySide6.QtCore import QLocale

    return language_for_locale(QLocale.system().name())
