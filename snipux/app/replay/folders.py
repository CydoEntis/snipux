"""Where the buffer is kept while it runs. Never between runs: it is emptied
when Instant replay is turned off, when Snipux quits, and at every start in
case the last run did not get to."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from snipux.app.recorder.takes import private_folder


def _candidates() -> tuple[Path, ...]:
    owner = f"-{os.getuid()}" if hasattr(os, "getuid") else ""
    return (
        Path(tempfile.gettempdir()) / f"snipux-replay{owner}",
        Path.home() / ".cache" / "snipux" / "replay",
    )


def buffer_folder() -> Path:
    """This user's own, readable by nobody else. Raises `OSError` where
    none can be had."""
    refused: OSError | None = None
    for folder in _candidates():
        try:
            if private_folder(folder):
                return folder
        except OSError as exc:
            refused = exc
    raise refused or OSError(f"no folder of its own for the replay: {_candidates()[0]}")


def empty_buffer_folders() -> None:
    """Delete whatever a buffer left, in either place it could be."""
    for folder in _candidates():
        if folder.is_dir() and not folder.is_symlink() and _ours(folder):
            shutil.rmtree(folder, ignore_errors=True)


def _ours(folder: Path) -> bool:
    """The temp folder is everyone's: a name in it may be somebody else's."""
    return not hasattr(os, "getuid") or folder.lstat().st_uid == os.getuid()
