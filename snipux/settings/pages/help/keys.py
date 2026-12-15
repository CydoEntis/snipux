"""The shortcuts a lesson shows the keys of, as this user has them bound.
None where one is off, or the desktop would not take it."""

from __future__ import annotations

from pathlib import Path

from .... import platform, setup_desktop
from ....lessons import model


def bound_keys(config_dir: Path | None = None) -> dict[str, str | None]:
    current = platform.current
    tools = current.tool_shortcut_problems
    return {
        model.SNIP_KEYS: _unless(setup_desktop.load_shortcut(config_dir), current.shortcut_problem),
        model.RECORD_KEYS: _unless(
            setup_desktop.load_record_shortcut(config_dir), current.record_shortcut_problem
        ),
        model.DRAW_KEYS: _unless(
            setup_desktop.load_draw_shortcut(config_dir), tools.get(setup_desktop.DRAW)
        ),
        model.REPLAY_KEYS: _unless(
            setup_desktop.load_replay_shortcut(config_dir), tools.get(setup_desktop.REPLAY)
        ),
        model.TEXT_KEYS: _unless(
            setup_desktop.load_text_shortcut(config_dir), tools.get(setup_desktop.TEXT)
        ),
    }


def _unless(shortcut: str | None, problem: str | None) -> str | None:
    return None if shortcut is None or problem is not None else shortcut
