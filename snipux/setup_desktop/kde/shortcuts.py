"""The shortcuts on KDE Plasma: actions in `shortcut_entry`'s desktop entry,
which KDE's shortcut service reads, on Wayland and X11 alike."""

from __future__ import annotations

from pathlib import Path

from ...config import human_shortcut, same_shortcut
from ...i18n import tr
from .. import xdg
from ..actions import ACTIONS, ShortcutAction, bound_after, load_action_shortcut
from ..entries import remove_entry
from ..launcher import find_console_script, shell_argument
from ..reports import NOTE, Bound
from . import kglobalaccel, sycoca
from .shortcut_entry import ENTRY, action_id, read_keys, render


def _entry_path(applications_dir: Path | None) -> Path:
    return (applications_dir or xdg.applications_dir()) / ENTRY


def kde_shortcut_is_set(action: ShortcutAction, *, applications_dir: Path | None = None) -> bool:
    return action.name in read_keys(_entry_path(applications_dir))


def find_kde_conflict(shortcut: str) -> str | None:
    """Who in KDE already has `shortcut`, as a short phrase, or None. None
    of Snipux's own counts, as with the other desktops."""
    for component, owner, action in kglobalaccel.holders(shortcut):
        if component != ENTRY:
            return tr("{owner}'s “{action}”", owner=owner, action=action)
    return None


def _refusal(shortcut: str, action: ShortcutAction) -> str | None:
    """Why an optional shortcut may not take `shortcut` -- the rule GNOME's
    has: one nobody asked for by name takes no key from whatever holds it."""
    if not action.optional:
        return None
    holder = find_kde_conflict(shortcut)
    if holder is None:
        return None
    return tr(
        "{keys} is already {holder}; "
        "Snipux left it unchanged and the {shortcut} was not bound.",
        keys=human_shortcut(shortcut), holder=holder, shortcut=action.label,
    )


def bind_kde_shortcut(
    exec_path: Path,
    shortcut: str | None = None,
    *,
    action: ShortcutAction,
    applications_dir: Path | None = None,
) -> str:
    """Give `action` its keys in the entry and tell KDE. A later Snipux
    shortcut holding the same keys loses them, as on the other desktops."""
    shortcut = shortcut or load_action_shortcut(action)
    if shortcut is None:
        return unbind_kde_shortcut(action=action, applications_dir=applications_dir)
    refusal = _refusal(shortcut, action)
    if refusal is not None:
        return refusal
    path = _entry_path(applications_dir)
    keys = read_keys(path)
    for later in bound_after(action):
        if same_shortcut(keys.get(later.name), shortcut):
            keys.pop(later.name)
    keys[action.name] = shortcut
    problem = _write(path, exec_path, keys, action)
    if problem is not None:
        return problem
    kglobalaccel.set_keys(action_id(action), shortcut)
    command = f"{shell_argument(exec_path)} {action.flag}"
    return Bound(tr(
        "Bound {keys} to run: {command}", keys=human_shortcut(shortcut), command=command
    ))


def unbind_kde_shortcut(
    *, action: ShortcutAction, applications_dir: Path | None = None
) -> str:
    path = _entry_path(applications_dir)
    keys = read_keys(path)
    if action.name not in keys:
        return tr("The Snipux {shortcut} was not set -- nothing to remove.", shortcut=action.label)
    keys.pop(action.name)
    exec_path = find_console_script()
    if keys and exec_path is not None:
        problem = _write(path, exec_path, keys, action)
    else:
        problem = None if remove_entry(path.parent, "shortcuts", ENTRY) else NOTE
        sycoca.rebuild()
    if problem is not None:
        return problem
    kglobalaccel.set_keys(action_id(action), None)
    return tr("Removed the Snipux {shortcut}.", shortcut=action.label)


def _write(path: Path, exec_path: Path, keys: dict[str, str], action: ShortcutAction) -> str | None:
    """None once written and KDE told; otherwise what went wrong. An entry
    that already says it is left alone: rebuilding KDE's cache takes a
    second, and setup binds every shortcut at each upgrade."""
    contents = render(exec_path, keys)
    try:
        if path.read_text(encoding="utf-8") == contents:
            return None
    except (OSError, UnicodeError):
        pass
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
    except OSError as exc:
        return NOTE + tr(
            "could not write the KDE {shortcut} to {path}: {problem}",
            shortcut=action.label, path=path, problem=exc,
        )
    sycoca.rebuild()
    return None


def remove_kde_shortcuts(applications_dir: Path | None = None) -> None:
    """Every shortcut at once, for `--remove`."""
    directory = applications_dir or xdg.applications_dir()
    bound = read_keys(directory / ENTRY)
    if remove_entry(directory, "shortcuts", ENTRY):
        sycoca.rebuild()
    for action in ACTIONS:
        if action.name in bound:
            kglobalaccel.set_keys(action_id(action), None)
