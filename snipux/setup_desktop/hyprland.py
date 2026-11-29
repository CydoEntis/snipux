"""The snip shortcut as a Hyprland binding, in the user's own config."""

from __future__ import annotations

import os
import posixpath
import shlex
import shutil
import subprocess
from pathlib import Path

from .. import handoff
from ..config import human_shortcut, load_shortcut
from . import xdg
from .hyprconfig import binding_block, binding_conflict, without_our_block


def is_hyprland_session() -> bool:
    desktops = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
    return "hyprland" in desktops or bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"))


def hyprland_config_dir() -> Path:
    return xdg.config_home() / "hypr"


def _binding_path(config_dir: Path) -> tuple[Path, bool]:
    """The file Snipux binds its shortcut in, and whether it is Lua."""
    lua_main = config_dir / "hyprland.lua"
    lua_bindings = config_dir / "bindings.lua"
    if lua_main.exists() or lua_bindings.exists():
        return lua_bindings, True
    return config_dir / "hyprland.conf", False


def _backup_before_edit(path: Path) -> Path | None:
    if not path.exists():
        return None
    backup = path.with_name(path.name + ".snipux.bak")
    suffix = 1
    while backup.exists():
        backup = path.with_name(path.name + f".snipux.bak.{suffix}")
        suffix += 1
    shutil.copy2(path, backup)
    return backup


def _reload_hyprland(run=subprocess.run) -> str:
    if shutil.which("hyprctl") is None:
        return " Hyprland will load it at the next reload."
    try:
        reloaded = run(
            ["hyprctl", "reload"], capture_output=True, text=True, timeout=5
        )
        checked = run(
            ["hyprctl", "configerrors"], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f" Note: could not reload Hyprland: {exc}"
    errors = (checked.stdout or checked.stderr or "").strip()
    if reloaded.returncode != 0:
        detail = (reloaded.stderr or reloaded.stdout or "reload failed").strip()
        return f" Note: hyprctl reload failed: {detail}"
    if checked.returncode != 0 or errors:
        return f" Note: Hyprland reports config errors: {errors or 'unknown error'}"
    return " Hyprland reloaded with no config errors."


def snip_command(exec_path: Path) -> str:
    """What Hyprland runs when the snip shortcut fires.

    The obvious command, ``<AppImage> --snip``, starts the whole AppImage
    (mount, bundled interpreter, imports) just to pass one byte to the
    snipux that is already running: ~90ms of a snip that takes ~330ms from
    key press to first paint, measured on Omarchy. This writes that byte to
    the resident's socket directly, which is what `handoff.forward` does,
    and takes ~3ms.

    ``nc`` failing for any reason -- not installed, a netcat without ``-U``,
    no resident listening, a stale socket -- falls through to the full
    command, which finds or becomes the resident exactly as before, so the
    shortcut can never do less than it used to.

    The socket's path is resolved here rather than left to ``$TMPDIR`` at
    press time: ``$`` means something to hyprland.conf, and the resident
    listens where `handoff.SERVER_NAME` says for the environment it started
    in, which a Hyprland session shares. One written by 1.4.1 or older names
    a socket that is gone, and so takes the full command until --setup. It,
    and the launcher's path below, are written with POSIX rules on purpose:
    this string goes into a Linux compositor config even when the helper
    runs on a Windows test runner.
    """
    request = handoff.SNIP_REQUEST.decode("ascii")
    socket = posixpath.join(os.environ.get("TMPDIR") or "/tmp", handoff.SERVER_NAME)
    script = (
        f"printf {shlex.quote(request)} | "
        f"nc -U {shlex.quote(socket)} 2>/dev/null"
        f" || exec {shlex.quote(exec_path.as_posix())} --snip"
    )
    return f"sh -c {shlex.quote(script)}"


def bind_hyprland_shortcut(
    exec_path: Path,
    shortcut: str | None = None,
    *,
    config_dir: Path | None = None,
    run=subprocess.run,
) -> str:
    shortcut = shortcut or load_shortcut()
    path, lua = _binding_path(config_dir or hyprland_config_dir())
    try:
        original = path.read_text() if path.exists() else ""
    except OSError as exc:
        return f"Note: could not read {path}: {exc}"
    without_ours, _had_ours = without_our_block(original, lua)
    if binding_conflict(without_ours, shortcut, lua) is not None:
        return (
            f"{human_shortcut(shortcut)} is already bound in {path}; "
            "Snipux left it unchanged."
        )

    command = snip_command(exec_path)
    block = binding_block(shortcut, command, lua)
    updated = without_ours + ("\n" if without_ours else "") + block
    if updated == original:
        return f"{human_shortcut(shortcut)} is already bound by Snipux in {path}."
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        backup = _backup_before_edit(path)
        path.write_text(updated)
    except OSError as exc:
        return f"Note: could not write the Hyprland shortcut to {path}: {exc}"
    backed_up = f" (backup: {backup})" if backup is not None else ""
    return (
        f"Bound {human_shortcut(shortcut)} to run: {command} in {path}{backed_up}."
        + _reload_hyprland(run)
    )


def unbind_hyprland_shortcut(
    *, config_dir: Path | None = None, run=subprocess.run
) -> str:
    config_root = config_dir or hyprland_config_dir()
    candidates = [
        (config_root / "bindings.lua", True),
        (config_root / "hyprland.conf", False),
    ]
    changed = []
    backups = []
    for path, lua in candidates:
        if not path.exists():
            continue
        try:
            original = path.read_text()
            updated, found = without_our_block(original, lua)
            if not found:
                continue
            backup = _backup_before_edit(path)
            path.write_text(updated)
        except OSError as exc:
            return f"Note: could not remove the Hyprland shortcut from {path}: {exc}"
        changed.append(path)
        if backup is not None:
            backups.append(backup)
    if not changed:
        return "The Snipux Hyprland shortcut was not set -- nothing to remove."
    message = "Removed the Snipux shortcut from " + ", ".join(map(str, changed)) + "."
    if backups:
        message += " Backups: " + ", ".join(map(str, backups)) + "."
    return message + _reload_hyprland(run)
