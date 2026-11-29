"""The two shortcuts on whichever Linux desktop this is."""

from __future__ import annotations

from pathlib import Path

from . import gnome, hyprland
from .actions import RECORD, SNIP, ShortcutAction, load_action_shortcut, shortcut_clash


def bind_linux_shortcut(
    exec_path: Path,
    shortcut: str | None = None,
    *,
    hypr_config_dir: Path | None = None,
    action: ShortcutAction = SNIP,
    config_dir: Path | None = None,
) -> str:
    """Bind `action`'s shortcut. For the record shortcut, no `shortcut` and
    none remembered means it is off, and whatever was bound for it is removed.
    """
    if action is RECORD:
        if shortcut is None:
            shortcut = load_action_shortcut(action, config_dir)
        if shortcut is None:
            return unbind_linux_shortcut(hypr_config_dir=hypr_config_dir, action=action)
        # Only this way round: the snip shortcut is the one that was there
        # first, and a clash is the record shortcut's to give way on.
        clash = shortcut_clash(shortcut, action, config_dir)
        if clash is not None:
            if linux_shortcut_is_set(action, hypr_config_dir=hypr_config_dir):
                unbind_linux_shortcut(hypr_config_dir=hypr_config_dir, action=action)
            return f"{clash} The {action.noun} was not bound."
    if hyprland.is_hyprland_session():
        return hyprland.bind_hyprland_shortcut(
            exec_path, shortcut, config_dir=hypr_config_dir, action=action
        )
    return gnome.bind_gnome_shortcut(exec_path, shortcut, action=action)


def shortcut_problem(report: str) -> str | None:
    """What went wrong, from what `bind_linux_shortcut` reported, or None
    where the shortcut works."""
    if report.startswith("Bound ") or "already bound by Snipux" in report:
        return None
    return report.removeprefix("Note: ")


def linux_shortcut_is_set(
    action: ShortcutAction, *, hypr_config_dir: Path | None = None
) -> bool:
    """Whether the desktop has a binding of Snipux's for `action`."""
    if hyprland.is_hyprland_session():
        return hyprland.hyprland_shortcut_is_set(action, config_dir=hypr_config_dir)
    return gnome.gnome_shortcut_is_set(action)


def unbind_linux_shortcut(
    *, hypr_config_dir: Path | None = None, action: ShortcutAction = SNIP
) -> str:
    if hyprland.is_hyprland_session():
        return hyprland.unbind_hyprland_shortcut(config_dir=hypr_config_dir, action=action)
    return gnome.unbind_gnome_shortcut(action=action)
