"""The snip shortcut on whichever Linux desktop this is."""

from __future__ import annotations

from pathlib import Path

from . import gnome, hyprland


def bind_linux_shortcut(
    exec_path: Path,
    shortcut: str | None = None,
    *,
    hypr_config_dir: Path | None = None,
) -> str:
    if hyprland.is_hyprland_session():
        return hyprland.bind_hyprland_shortcut(
            exec_path, shortcut, config_dir=hypr_config_dir
        )
    return gnome.bind_gnome_shortcut(exec_path, shortcut)


def shortcut_problem(report: str) -> str | None:
    """What went wrong, from what `bind_linux_shortcut` reported, or None
    where the shortcut works."""
    if report.startswith("Bound ") or "already bound by Snipux" in report:
        return None
    return report.removeprefix("Note: ")


def unbind_linux_shortcut(*, hypr_config_dir: Path | None = None) -> str:
    if hyprland.is_hyprland_session():
        return hyprland.unbind_hyprland_shortcut(config_dir=hypr_config_dir)
    return gnome.unbind_gnome_shortcut()
