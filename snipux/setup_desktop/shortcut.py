"""The shortcuts on whichever Linux desktop this is."""

from __future__ import annotations

from pathlib import Path

from ..i18n import tr
from . import gnome, hyprland, kde
from .actions import SNIP, ShortcutAction, load_action_shortcut, shortcut_clash
from .reports import NOTE, Bound


def bind_linux_shortcut(
    exec_path: Path,
    shortcut: str | None = None,
    *,
    hypr_config_dir: Path | None = None,
    action: ShortcutAction = SNIP,
    config_dir: Path | None = None,
) -> str:
    """Bind `action`'s shortcut. For an optional one, no `shortcut` and none
    remembered means it is off, and whatever was bound for it is removed.
    """
    if action.optional:
        if shortcut is None:
            shortcut = load_action_shortcut(action, config_dir)
        if shortcut is None:
            return unbind_linux_shortcut(hypr_config_dir=hypr_config_dir, action=action)
        clash = shortcut_clash(shortcut, action, config_dir)
        if clash is not None:
            if linux_shortcut_is_set(action, hypr_config_dir=hypr_config_dir):
                unbind_linux_shortcut(hypr_config_dir=hypr_config_dir, action=action)
            return clash + " " + tr("The {shortcut} was not bound.", shortcut=action.label)
    if hyprland.is_hyprland_session():
        return hyprland.bind_hyprland_shortcut(
            exec_path, shortcut, config_dir=hypr_config_dir, action=action
        )
    if kde.is_kde_session():
        return kde.bind_kde_shortcut(exec_path, shortcut, action=action)
    return gnome.bind_gnome_shortcut(exec_path, shortcut, action=action)


def shortcut_problem(report: str) -> str | None:
    """What went wrong, from what `bind_linux_shortcut` reported, or None
    where the shortcut works."""
    # The English as well as the type: a report made up elsewhere -- a fake,
    # a test -- is a plain string, and says it in English.
    if isinstance(report, Bound) or report.startswith("Bound "):
        return None
    if "already bound by Snipux" in report:
        return None
    return report.removeprefix(NOTE).removeprefix("Note: ")


def linux_shortcut_is_set(
    action: ShortcutAction, *, hypr_config_dir: Path | None = None
) -> bool:
    """Whether the desktop has a binding of Snipux's for `action`."""
    if hyprland.is_hyprland_session():
        return hyprland.hyprland_shortcut_is_set(action, config_dir=hypr_config_dir)
    if kde.is_kde_session():
        return kde.kde_shortcut_is_set(action)
    return gnome.gnome_shortcut_is_set(action)


def unbind_linux_shortcut(
    *, hypr_config_dir: Path | None = None, action: ShortcutAction = SNIP
) -> str:
    if hyprland.is_hyprland_session():
        return hyprland.unbind_hyprland_shortcut(config_dir=hypr_config_dir, action=action)
    if kde.is_kde_session():
        return kde.unbind_kde_shortcut(action=action)
    return gnome.unbind_gnome_shortcut(action=action)
