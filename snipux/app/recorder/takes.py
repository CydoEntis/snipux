"""A recording's files: where one is made, kept, and cleaned up.

The only copy of a recording is under `recording_temp_dir()` until it lands,
so what is here never deletes one it cannot tell from junk.
"""

from __future__ import annotations

import errno
import os
import shutil
import stat
import tempfile
from pathlib import Path

from snipux import design, log, output, setup_desktop

def private_folder(folder: Path) -> bool:
    """Make `folder` if need be, and say whether it is this user's alone.

    The shared temp folder is anyone's to write in, so a name in it that is
    already there may be somebody else's: a symlink, or a folder they own
    and can look into while a recording is being written.
    """
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not hasattr(os, "getuid"):
        # Windows' temp folder is inside the user's own profile already.
        return True
    found = folder.lstat()
    if not stat.S_ISDIR(found.st_mode) or found.st_uid != os.getuid():
        return False
    folder.chmod(0o700)
    return True


def recording_temp_dir() -> Path:
    """The one dedicated subdirectory a recording's working file lives
    under while it is in progress (recording.md ticket 9) -- created on
    demand, not assumed to exist.

    Not the bare system temp dir a placeholder `NamedTemporaryFile` used to
    land in directly: a dedicated subdirectory is what makes "everything
    already here at startup" (see `sweep_recording_temp_dir`) mean
    "recordings this app itself left behind", rather than every other
    application's litter in `/tmp`.

    One per user, and readable by nobody else: a second person's snipux on
    the same machine could neither write in nor tidy a folder the first
    one's made. Raises `OSError` where none can be had.
    """
    owner = f"-{os.getuid()}" if hasattr(os, "getuid") else ""
    candidates = (
        Path(tempfile.gettempdir()) / f"snipux-recording{owner}",
        Path.home() / ".cache" / "snipux" / "recording",
    )
    refused: OSError | None = None
    for directory in candidates:
        try:
            if private_folder(directory):
                return directory
        except OSError as exc:
            refused = exc
    raise refused or OSError(f"no folder of its own to record into: {candidates[0]}")


# Inside the folder above: what Copy put on the clipboard, which is a
# reference to the file and so needs it kept until the next launch.
COPIED_FOLDER = "copied"
# Beside a thrown-away take Windows would not delete while its recorder had
# it open, so the next launch can tell it from one worth recovering.
DISCARDED_SUFFIX = ".discarded"
# What joining a paused recording makes on the way. The pieces are still
# there for as long as these are, so they are never worth recovering.
# The fast Windows recorder's are its lists, ffmpeg's progress and log, and
# a join cut short.
_JOIN_LEFTOVERS = (
    ".pieces.txt", ".av.webm", ".joined.webm",
    ".video.txt", ".sound0.txt", ".sound1.txt", ".sound2.txt",
    ".progress.txt", ".log.txt", ".joining.mp4",
)


def recovered_folder() -> Path:
    """Where a recording that could not go where it was meant to is kept.

    Beside the default recordings and not in the folder Settings names:
    that folder is most often the one that just refused it.
    """
    return setup_desktop.default_recording_folder() / "Recovered"


def move_whole(source: Path, destination: Path) -> None:
    """Move a finished recording, so that `destination` is all of it or
    absent.

    The folder recorded into and the one kept in are routinely on different
    disks, and `shutil.move` copies straight to the real name -- so a full
    disk left a stub there that looked like the recording. Copied under a
    `.part` name and renamed instead, the same as a picture is written.
    """
    try:
        os.rename(source, destination)
        return
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
    part = destination.with_name(f"{destination.name}.part")
    try:
        shutil.copy2(source, part)
        os.replace(part, destination)
    except OSError:
        part.unlink(missing_ok=True)
        raise
    remove_take(source)


def remove_take(path: Path) -> None:
    """Delete a recording nobody wants any more, or mark it for the next
    launch to delete where it cannot be deleted yet."""
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        log.note(f"Note: {path} could not be deleted yet: {exc}")
        try:
            path.with_name(path.name + DISCARDED_SUFFIX).touch()
        except OSError:
            # The next launch will keep it, which is the safe way round.
            pass


def unused_recording_path(folder: Path, extension: str) -> Path:
    """A name in `folder` no recording has yet, from the Settings pattern."""
    return output._unused_path(
        folder,
        setup_desktop.load_recording_filename_pattern(),
        extension,
        design.tokens.RECORDING_FILENAME_DEFAULT,
    )


def keep_take(path: Path) -> Path | None:
    """Put a recording that could not be finished or saved somewhere it will
    be found, and return where it is -- or None when there is nothing to
    keep. Never raises: this is what runs when everything else has failed.

    The recordings folder, then the recovered one, then where it already
    is, which the next launch tries again rather than deleting.
    """
    try:
        if not path.is_file() or path.stat().st_size == 0:
            return None
    except OSError:
        return None
    extension = path.suffix.lstrip(".") or "mp4"
    for folder in (setup_desktop.load_recording_folder, recovered_folder):
        try:
            destination = unused_recording_path(folder(), extension)
            move_whole(path, destination)
            return destination
        except (OSError, ValueError) as exc:
            log.note(f"Note: {path} could not be kept in a recordings folder: {exc}")
    return path


def sweep_recording_temp_dir() -> list[Path]:
    """Delete what is certainly junk from `recording_temp_dir()`, and return
    the recordings left in it.

    Called once, at startup, before anything else runs -- only one recording
    is ever active at a time and this process wasn't running a moment ago, so
    anything already there is necessarily left over, not a live recording
    something else still needs. What is left over is not all junk, though: a
    recording snipux died in the middle of, or could not save, is the only
    copy of it there is. Those are returned, to be recovered.

    Never raises. It runs before there is a tray to say anything from, and a
    file that will not go away is no reason for snipux not to start.
    """
    try:
        directory = recording_temp_dir()
        leftovers = sorted(directory.iterdir())
    except OSError as exc:
        log.note(f"Note: the recording folder could not be tidied: {exc}")
        return []
    try:
        copied = sorted((directory / COPIED_FOLDER).iterdir())
    except OSError:
        copied = []
    return [leftover for leftover in [*copied, *leftovers] if _worth_recovering(leftover)]


def _worth_recovering(leftover: Path) -> bool:
    """Whether `leftover` is a recording nobody has decided about. One that
    is not is deleted here."""
    try:
        if not leftover.is_file():
            return False
        marker = leftover.with_name(leftover.name + DISCARDED_SUFFIX)
        if (
            leftover.name.endswith(DISCARDED_SUFFIX)
            or leftover.parent.name == COPIED_FOLDER
            or marker.exists()
            or leftover.stat().st_size == 0
            or leftover.name.endswith(_JOIN_LEFTOVERS)
        ):
            leftover.unlink(missing_ok=True)
            return False
        return True
    except OSError as exc:
        log.note(f"Note: {leftover} could not be deleted: {exc}")
        return False


def free_path(folder: Path, stem: str, suffix: str) -> Path:
    """`stem` in `folder`, numbered if something has that name already."""
    destination = folder / f"{stem}{suffix}"
    number = 2
    while destination.exists():
        destination = folder / f"{stem} ({number}){suffix}"
        number += 1
    return destination


def has_content(path: Path) -> bool:
    try:
        return path.stat().st_size > 0
    except OSError:
        return False


def move_aside_for_clipboard(path: Path) -> Path:
    """Put a copied recording where the next launch will not take it for
    one that was lost. A rename within the folder; if even that fails
    the file stays put, and the worst of it is being recovered once."""
    try:
        folder = path.parent / COPIED_FOLDER
        folder.mkdir(exist_ok=True)
        moved = folder / path.name
        os.replace(path, moved)
        return moved
    except OSError as exc:
        log.note(f"Note: {path} could not be moved aside: {exc}")
        return path
