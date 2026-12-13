"""The Snipux Pro key this computer was activated with.

One object under `pro_licence`, written only while Pro is in force
(`pro.is_enforced`). `checked_at` is when Lemon Squeezy last answered a
check, in seconds since the epoch; `refused` is what it said at the last
check that said no, or empty.
"""

from __future__ import annotations

from pathlib import Path

from . import store

_KEY = "pro_licence"
_TEXTS = ("key", "instance_id", "computer", "refused")


def load_pro_licence(config_dir: Path | None = None) -> dict:
    """Every field, each of its own type whatever the file holds."""
    stored = store.read(config_dir).get(_KEY)
    stored = stored if isinstance(stored, dict) else {}
    loaded = {name: _text(stored.get(name)) for name in _TEXTS}
    checked = stored.get("checked_at")
    numeric = isinstance(checked, (int, float)) and not isinstance(checked, bool)
    loaded["checked_at"] = float(checked) if numeric else 0.0
    return loaded


def save_pro_licence(licence: dict, config_dir: Path | None = None) -> bool:
    return store.write(_KEY, licence, config_dir)


def forget_pro_licence(config_dir: Path | None = None) -> bool:
    return store.write(_KEY, {}, config_dir)


def _text(value) -> str:
    return value if isinstance(value, str) else ""
