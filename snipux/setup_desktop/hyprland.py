"""The shortcuts as Hyprland bindings, in the user's own config."""

from __future__ import annotations

import os
import posixpath
import shlex
import shutil
import subprocess
from pathlib import Path

from .. import handoff
from ..config import human_shortcut
from ..i18n import tr
from . import omarchy, xdg
from .actions import ACTIONS, SNIP, ShortcutAction, bound_after, load_action_shortcut
from .hyprconfig import binding_block, binding_conflict, block_in, without_our_block
from .reports import NOTE, Bound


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
        return " " + tr("Hyprland will load it at the next reload.")
    try:
        reloaded = run(
            ["hyprctl", "reload"], capture_output=True, text=True, timeout=5
        )
        checked = run(
            ["hyprctl", "configerrors"], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return " " + NOTE + tr("could not reload Hyprland: {problem}", problem=exc)
    errors = (checked.stdout or checked.stderr or "").strip()
    if reloaded.returncode != 0:
        detail = (reloaded.stderr or reloaded.stdout or "reload failed").strip()
        return " " + NOTE + tr("hyprctl reload failed: {detail}", detail=detail)
    if checked.returncode != 0 or errors:
        return " " + NOTE + tr(
            "Hyprland reports config errors: {errors}", errors=errors or tr("unknown error")
        )
    return " " + tr("Hyprland reloaded with no config errors.")


def shortcut_command(exec_path: Path, action: ShortcutAction = SNIP) -> str:
    """What Hyprland runs when one of the shortcuts fires.

    The obvious command, ``<AppImage> --snip``, starts the whole AppImage
    (mount, bundled interpreter, imports) just to pass one byte to the
    snipux that is already running: ~90ms of a snip that takes ~330ms from
    key press to first paint, measured on Omarchy. This writes that byte to
    the resident's socket directly, which is what `handoff.forward` does,
    and takes ~3ms. Each shortcut sends a byte of its own.

    ``nc`` is tried first and ``socat`` second, since Omarchy ships only the
    latter. Both failing for any reason -- not installed, a netcat without
    ``-U``, no resident listening, a stale socket -- falls through to the
    full command, which finds or becomes the resident, so the shortcut can
    never do less than that.

    The socket's path is resolved here rather than left to ``$TMPDIR`` at
    press time: ``$`` means something to hyprland.conf, and the resident
    listens where `handoff.SERVER_NAME` says for the environment it started
    in, which a Hyprland session shares. One written by 1.4.1 or older names
    a socket that is gone, and so takes the full command until --setup. It,
    and the launcher's path below, are written with POSIX rules on purpose:
    this string goes into a Linux compositor config even when the helper
    runs on a Windows test runner.
    """
    request = action.request.decode("ascii")
    socket = posixpath.join(os.environ.get("TMPDIR") or "/tmp", handoff.SERVER_NAME)
    send = f"printf {shlex.quote(request)} | "
    script = (
        f"{send}nc -U {shlex.quote(socket)} 2>/dev/null"
        f" || {send}socat -u - {shlex.quote('UNIX-CONNECT:' + socket)} 2>/dev/null"
        f" || exec {shlex.quote(exec_path.as_posix())} {action.flag}"
    )
    return f"sh -c {shlex.quote(script)}"


def find_hyprland_conflict(shortcut: str, *, config_dir: Path | None = None) -> str | None:
    """Where this Hyprland config already binds `shortcut`, as a short phrase,
    or None when nothing found holds it.

    No block of Snipux's own counts: which of its shortcuts has which
    combination is for whoever is choosing them to compare, and what
    the file still says is what that choice is about to replace.
    """
    path, lua = _binding_path(config_dir or hyprland_config_dir())
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
    except (OSError, UnicodeError):
        return None
    for action in ACTIONS:
        text, _had = without_our_block(text, lua, action)
    held = _held(text, shortcut, path, lua)
    return held[0] if held is not None else None


def _held(text: str, shortcut: str, path: Path, lua: bool) -> tuple[str, str] | None:
    """Who in `text`, or in Omarchy's defaults behind it, has `shortcut`: a
    phrase for it, and whatever more there is to say."""
    if binding_conflict(text, shortcut, lua) is not None:
        return tr("bound in {path}", path=path), ""
    default = omarchy.default_conflict(text, shortcut) if lua else None
    if default is not None:
        return tr("one of Omarchy's own bindings"), f" -- {default}"
    return None


def _others(original: str, action: ShortcutAction, shortcut: str, lua: bool) -> str:
    """What `action`'s block is written beside.

    It takes its key from the block of any shortcut bound after it: one key
    cannot be both, and that block is either about to move to another or has
    lost a clash that is its own to lose.
    """
    others, _had = without_our_block(original, lua, action)
    for later in bound_after(action):
        block = block_in(others, later, lua)
        if block is not None and binding_conflict(block, shortcut, lua):
            others, _had = without_our_block(others, lua, later)
    return others


def bind_hyprland_shortcut(
    exec_path: Path,
    shortcut: str | None = None,
    *,
    config_dir: Path | None = None,
    run=subprocess.run,
    action: ShortcutAction = SNIP,
) -> str:
    """Write `action`'s bind into the Hyprland config, inside a marked block
    of its own, so writing or removing either leaves the other as it was.

    Refused, and nothing written, when the combination is already bound: by a
    line of the user's own, by one of Omarchy's defaults, or by a Snipux
    shortcut that is bound before it.
    """
    shortcut = shortcut or load_action_shortcut(action)
    if shortcut is None:
        return unbind_hyprland_shortcut(config_dir=config_dir, run=run, action=action)
    path, lua = _binding_path(config_dir or hyprland_config_dir())
    try:
        original = path.read_text(encoding="utf-8") if path.exists() else ""
    except (OSError, UnicodeError) as exc:
        return NOTE + tr("could not read {path}: {problem}", path=path, problem=exc)
    others = _others(original, action, shortcut, lua)
    held = _held(others, shortcut, path, lua)
    if held is not None:
        return tr(
            "{keys} is already {holder}; Snipux left it unchanged.",
            keys=human_shortcut(shortcut), holder="".join(held),
        )

    command = shortcut_command(exec_path, action)
    block = binding_block(shortcut, command, lua, action)
    without_ours, _had = without_our_block(original, lua, action)
    # Compared by its block and not by the whole file: a block is re-added at
    # the end, so with two of them a rebind of the upper one to the key it
    # already has would swap them -- a write, a backup and a reload for no
    # change at all.
    if block_in(original, action, lua) == block and others == without_ours:
        return Bound(tr(
            "{keys} is already bound by Snipux in {path}.",
            keys=human_shortcut(shortcut), path=path,
        ))
    return _write_bind(
        path, others + ("\n" if others else "") + block,
        tr("{keys} to run: {command}", keys=human_shortcut(shortcut), command=command),
        action, run,
    )


def _write_bind(path: Path, text: str, what: str, action: ShortcutAction, run) -> str:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        backup = _backup_before_edit(path)
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        return NOTE + tr(
            "could not write the Hyprland {shortcut} to {path}: {problem}",
            shortcut=action.label, path=path, problem=exc,
        )
    if backup is None:
        bound = tr("Bound {what} in {path}.", what=what, path=path)
    else:
        bound = tr("Bound {what} in {path} (backup: {backup}).", what=what, path=path, backup=backup)
    return Bound(bound + _reload_hyprland(run))


def _bound_files(config_root: Path) -> list[tuple[Path, bool]]:
    """Every file Snipux may have bound a shortcut in, and whether it is Lua."""
    candidates = [
        (config_root / "bindings.lua", True),
        (config_root / "hyprland.conf", False),
    ]
    return [(path, lua) for path, lua in candidates if path.exists()]


def hyprland_shortcut_is_set(
    action: ShortcutAction, *, config_dir: Path | None = None
) -> bool:
    """Whether `action` has a block in the Hyprland config."""
    for path, lua in _bound_files(config_dir or hyprland_config_dir()):
        try:
            if block_in(path.read_text(encoding="utf-8"), action, lua) is not None:
                return True
        except (OSError, UnicodeError):
            continue
    return False


def unbind_hyprland_shortcut(
    *,
    config_dir: Path | None = None,
    run=subprocess.run,
    action: ShortcutAction = SNIP,
) -> str:
    changed = []
    backups = []
    for path, lua in _bound_files(config_dir or hyprland_config_dir()):
        try:
            original = path.read_text(encoding="utf-8")
            updated, found = without_our_block(original, lua, action)
            if not found:
                continue
            backup = _backup_before_edit(path)
            path.write_text(updated, encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return NOTE + tr(
                "could not remove the Hyprland {shortcut} from {path}: {problem}",
                shortcut=action.label, path=path, problem=exc,
            )
        changed.append(path)
        if backup is not None:
            backups.append(backup)
    if not changed:
        return tr(
            "The Snipux Hyprland {shortcut} was not set -- nothing to remove.",
            shortcut=action.label,
        )
    message = tr(
        "Removed the Snipux {shortcut} from {paths}.",
        shortcut=action.label, paths=", ".join(map(str, changed)),
    )
    if backups:
        message += " " + tr("Backups: {paths}.", paths=", ".join(map(str, backups)))
    return message + _reload_hyprland(run)
