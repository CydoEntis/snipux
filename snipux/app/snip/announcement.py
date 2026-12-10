"""The notification that says a snip was copied or saved, and what its
buttons do.

The overlay has a toast of its own and the user never sees it: it closes as
the toast goes up. A snip headed for the review window gets no notification,
since the window opening says it.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from snipux import history, output, platform, setup_desktop
from snipux.app.editors import EditorWindows
from snipux.app.notices import Notices
from snipux.app.recents.saves import RecentSaves
from snipux.i18n import tr

_OPEN = "open"
_EDIT = "edit"
_SAVE = "save"

# More than any notification draws one.
_PICTURE_PX = 256


class SnipAnnouncement:
    def __init__(self, saves: RecentSaves, editors: EditorWindows, notices: Notices):
        self._saves = saves
        self._editors = editors
        self._notices = notices

    def show(self, image: QImage, path: Path | None, copied: bool) -> None:
        """`path` is None for a snip that only went to the clipboard, and
        `copied` says a saved one went there as well."""
        notification = platform.ActionNotification(
            _title(path, copied), _detail(image, path), _thumbnail(image), _buttons(path)
        )
        # A saved snip is read back from its file. One that is only copied is
        # held here for as long as its buttons work, in a copy of its own:
        # the overlay's image is backed by buffers that go when it does.
        kept = image.copy() if path is None else None
        self._notices.confirm_with_actions(
            notification, _plainly(path, copied), partial(self._act, kept, path)
        )

    def _act(self, image: QImage | None, path: Path | None, key: str) -> None:
        if key == _OPEN:
            self._saves.open(path)
        elif key == _SAVE:
            self._save(image)
        elif path is not None:
            self._editors.open_path(path)
        else:
            self._editors.open_picture(image)

    def _save(self, image: QImage) -> None:
        def written(path: Path | None, error: OSError | None) -> None:
            if error is not None:
                self._notices.warn(tr("Could not save: {problem}", problem=error))
                return
            history.remember_thumbnail(path, image)
            self._saves.add(path)
            self._notices.confirm(tr("Saved to {file}", file=_short(path)))

        try:
            output.save_image_later(
                image, setup_desktop.load_save_folder(), on_written=written
            )
        except OSError as problem:
            written(None, problem)


def _title(path: Path | None, copied: bool) -> str:
    if path is None:
        return tr("Screenshot copied")
    return tr("Screenshot saved and copied") if copied else tr("Screenshot saved")


def _detail(image: QImage, path: Path | None) -> str:
    """Physical pixels, which is what the picture is."""
    size = f"{image.width()} × {image.height()}"
    if path is None:
        return size
    try:
        size = f"{size} · {_file_size(path.stat().st_size)}"
    except OSError:
        pass  # Moved already: where it went is still worth saying.
    return f"{size}\n{_short(path)}"


def _file_size(count: int) -> str:
    if count < 1_000_000:
        return tr("{size} kB", size=f"{count / 1000:.1f}")
    return tr("{size} MB", size=f"{count / 1_000_000:.1f}")


def _short(path: Path) -> str:
    """The folder and the name: the part that answers "where did that go",
    where a whole path elides to uselessness in a notification."""
    return f"{path.parent.name}/{path.name}"


def _plainly(path: Path | None, copied: bool) -> str:
    """For a balloon, which has one line to say it in."""
    if path is None:
        return tr("Copied to clipboard")
    if copied:
        return tr("Copied and saved to {file}", file=_short(path))
    return tr("Saved to {file}", file=_short(path))


def _buttons(path: Path | None) -> tuple[tuple[str, str], ...]:
    clicked = (platform.CLICKED, tr("Edit"))
    edit = (_EDIT, tr("Edit"))
    if path is None:
        return (clicked, edit, (_SAVE, tr("Save")))
    return (clicked, (_OPEN, tr("Open")), edit)


def _thumbnail(image: QImage) -> QImage:
    if max(image.width(), image.height()) <= _PICTURE_PX:
        return image.copy()
    return image.scaled(
        _PICTURE_PX, _PICTURE_PX,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
