"""Whether Snipux counts itself once a day (`snipux.usage`), and when it
last did."""

from __future__ import annotations

from pathlib import Path

from . import store


def load_count_usage(config_dir: Path | None = None) -> bool:
    """Whether the daily count is sent. On unless switched off."""
    return store.read(config_dir).get("count_usage") is not False


def save_count_usage(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("count_usage", bool(enabled), config_dir)


def load_usage_counted_on(config_dir: Path | None = None) -> str:
    """The day snipux.com last answered the count, as `YYYY-MM-DD`, or
    empty. A date for the reason `load_update_checked_on` gives."""
    stored = store.read(config_dir).get("usage_counted_on")
    return stored if isinstance(stored, str) else ""


def save_usage_counted_on(day: str, config_dir: Path | None = None) -> bool:
    return store.write("usage_counted_on", day, config_dir)
