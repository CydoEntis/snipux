"""Giving an open file another name."""

from __future__ import annotations

from pathlib import Path

from .. import setup_desktop
from ..i18n import tr
from ..player import PlayerWindow
from .files import Page


class CannotRename(Exception):
    """Why a file keeps the name it has."""


def renamed_path(old: Path, typed: str) -> Path:
    """Where `old` goes when `typed` is its new name. It keeps its kind: a
    name typed without the ending gets the old one."""
    if "/" in typed or "\\" in typed or typed.strip(".") == "":
        raise CannotRename(tr("A file name cannot have a slash in it."))
    if Path(typed).suffix.lower() != old.suffix.lower():
        typed += old.suffix
    return old.with_name(typed)


def can_rename(page: Page) -> bool:
    if page.document_path is None:
        return False
    # A recording is loaded afresh under its new name, which would drop
    # edits that are not exported.
    return not (isinstance(page, PlayerWindow) and page.has_unsaved_work)


def rename(page: Page, typed: str) -> None:
    old = page.document_path
    new = renamed_path(old, typed)
    if new == old:
        return
    if new.exists():
        raise CannotRename(tr("There is already a file with that name."))
    try:
        old.rename(new)
    except OSError as problem:
        raise CannotRename(str(problem)) from problem
    setup_desktop.add_recent_capture(new)
    if isinstance(page, PlayerWindow):
        page.open_path(new)
    else:
        page.follow_rename(new)
