"""What says a snip was copied or saved, and what its buttons do.

The result card where one can be put on screen, and otherwise a desktop
notification. The overlay has a toast of its own and the user never sees it:
it closes as the toast goes up.
"""

from __future__ import annotations

import datetime
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QImage

from snipux import history, output, platform, setup_desktop
from snipux.app.editors import EditorWindows
from snipux.app.notices import Notices
from snipux.app.recents.saves import RecentSaves, gone
from snipux.i18n import tr
from snipux.resultcard import Answer, CardAction, CardContent, ResultCard, ResultCards

_OPEN = "open"
_EDIT = "edit"
_SAVE = "save"

# More than any notification draws one.
_PICTURE_PX = 256


class SnipAnnouncement:
    def __init__(
        self,
        saves: RecentSaves,
        editors: EditorWindows,
        notices: Notices,
        cards: ResultCards | None = None,
    ):
        self._saves = saves
        self._editors = editors
        self._notices = notices
        self._cards = cards

    def show(
        self, image: QImage, path: Path | None, copied: bool,
        near: QRectF | None = None, window: str = "",
    ) -> None:
        """`path` is None for a snip that only went to the clipboard, and
        `copied` says a saved one went there as well. `near` is where on the
        desktop it was taken from, and `window` the title of the window it was
        of."""
        # A saved snip is read back from its file. One that is only copied is
        # held here for as long as its buttons work, in a copy of its own:
        # the overlay's image is backed by buffers that go when it does.
        kept = image.copy() if path is None else None
        notify = partial(self._notify, self._notification(image, path, copied), kept, path, copied)
        if self._cards is None or not self._cards.available():
            notify()
            return
        if path is None:
            content = self._copied_card(_thumbnail(image), kept, window)
        else:
            content = self._saved_card(_thumbnail(image), image.size(), path, copied)
        self._show_card(content, near, notify)

    def show_opened(self, image: QImage, near: QRectF | None = None) -> None:
        """A snip that went straight to Edit. The window says so too, which is
        why there is no notification for it."""
        if self._cards is not None and self._cards.available():
            content = CardContent(
                tr("Opened in Edit"), _thumbnail(image), detail=_pixels(image.size())
            )
            self._show_card(content, near, lambda: None)

    def _show_card(
        self, content: CardContent, near: QRectF | None, otherwise: Callable[[], None]
    ) -> None:
        """On the next turn of the event loop: the overlay is still up, and
        must not wait for a compositor to place a card before it closes."""

        def show() -> None:
            if self._cards.show(content, near) is None:
                otherwise()

        QTimer.singleShot(0, show)

    def _copied_card(self, picture: QImage, kept: QImage, window: str) -> CardContent:
        title = tr("Copied to clipboard")
        edit = partial(self._edit, kept, None)
        item = output.CopiedItem("image", kept, datetime.datetime.now())
        return CardContent(
            title,
            picture,
            detail=" · ".join(filter(None, (_pixels(kept.size()), window))),
            actions=(
                CardAction(
                    "save", tr("Save"), partial(self._save_from_card, kept), done=tr("Saved")
                ),
                _edit_action(edit),
            ),
            on_open=edit,
            drag=partial(history.drag_out, item),
            spoken=_spoken(title, kept.size()),
        )

    def _saved_card(
        self, picture: QImage, size: QSize, path: Path, copied: bool,
        answered: CardAction | None = None,
    ) -> CardContent:
        """A copied one has its folder to offer; one that was only saved has
        yet to be copied. `answered` is the button that made it so, which
        stays, with the folder after the others."""
        title = tr("Copied and saved") if copied else tr("Saved")
        edit = partial(self._edit, None, path)
        folder = CardAction(
            "folder", tr("Open folder"), partial(_open_folder, path),
            icon_only=answered is not None,
        )
        copy = CardAction(
            "copy", tr("Copy"), partial(self._copy_from_card, picture, path), done=tr("Copied")
        )
        if answered is not None:
            actions = (answered, _edit_action(edit), folder)
        else:
            actions = (folder if copied else copy, _edit_action(edit))
        return CardContent(
            title,
            picture,
            detail=_from_home(path),
            actions=actions,
            on_open=edit,
            drag=partial(history.drag_out, path),
            spoken=_spoken(title, size),
        )

    def _save_from_card(self, image: QImage, card: ResultCard) -> None:
        pressed = card.action("save")

        def saved(path: Path | None, error: OSError | None) -> None:
            if path is None:
                card.show_content(replace(
                    card.content, title=tr("Could not save"), detail=error.strerror or str(error), failed=True,
                    actions=_with(card.content.actions, pressed, Answer.FAILED), spoken="",
                ))
                return
            card.show_content(self._saved_card(
                _thumbnail(image), image.size(), path, True,
                replace(pressed, answer=Answer.DONE),
            ))

        self._save(image, saved)

    def _copy_from_card(self, picture: QImage, path: Path, card: ResultCard) -> None:
        pressed = card.action("copy")
        image = QImage(str(path))
        if image.isNull():
            card.show_content(replace(
                card.content, title=tr("Could not copy"), detail=gone(path), failed=True,
                actions=_with(card.content.actions, pressed, Answer.FAILED), spoken="",
            ))
            return
        output.copy_image_to_clipboard(image, saved_as=path)
        card.show_content(self._saved_card(
            picture, image.size(), path, True, replace(pressed, answer=Answer.DONE)
        ))

    def _notification(
        self, image: QImage, path: Path | None, copied: bool
    ) -> platform.ActionNotification:
        return platform.ActionNotification(
            _title(path, copied), _detail(image, path), _thumbnail(image), _buttons(path)
        )

    def _notify(
        self,
        notification: platform.ActionNotification,
        kept: QImage | None,
        path: Path | None,
        copied: bool,
    ) -> None:
        self._notices.confirm_with_actions(
            notification, _plainly(path, copied), partial(self._act, kept, path)
        )

    def _act(self, image: QImage | None, path: Path | None, key: str) -> None:
        if key == _OPEN:
            self._saves.open(path)
        elif key == _SAVE:
            self._save(image, self._say_saved)
        else:
            self._edit(image, path)

    def _edit(self, image: QImage | None, path: Path | None) -> None:
        if path is not None:
            self._editors.open_path(path)
        else:
            self._editors.open_picture(image)

    def _say_saved(self, path: Path | None, error: OSError | None) -> None:
        if path is None:
            self._notices.warn(tr("Could not save: {problem}", problem=error))
        else:
            self._notices.confirm(tr("Saved to {file}", file=_short(path)))

    def _save(self, image: QImage, then: Callable[[Path | None, OSError | None], None]) -> None:
        """Write `image` into the save folder, and tell `then` where, or why
        not."""

        def written(path: Path | None, error: OSError | None) -> None:
            if error is not None:
                then(None, error)
                return
            history.remember_thumbnail(path, image)
            self._saves.add(path)
            then(path, None)

        try:
            output.save_image_later(
                image, setup_desktop.load_save_folder(), on_written=written
            )
        except OSError as problem:
            written(None, problem)


def _edit_action(edit: Callable[[], None]) -> CardAction:
    return CardAction("edit", tr("Edit"), lambda card: card.leave_for("edit", edit))


def _with(
    actions: tuple[CardAction, ...], pressed: CardAction, answer: Answer
) -> tuple[CardAction, ...]:
    return tuple(
        replace(each, answer=answer if each.icon == pressed.icon else each.answer)
        for each in actions
    )


def _open_folder(path: Path, card: ResultCard) -> None:
    folder = QUrl.fromLocalFile(str(path.parent))
    card.leave_for("folder", partial(QDesktopServices.openUrl, folder))


def _pixels(size: QSize) -> str:
    """Physical pixels, which is what the picture is."""
    return f"{size.width()} × {size.height()}"


def _spoken(title: str, size: QSize) -> str:
    return tr(
        "{title}, {width} by {height}",
        title=title, width=size.width(), height=size.height(),
    )


def _from_home(path: Path) -> str:
    try:
        return f"~/{path.relative_to(Path.home()).as_posix()}"
    except ValueError:
        return str(path)


def _title(path: Path | None, copied: bool) -> str:
    if path is None:
        return tr("Screenshot copied")
    return tr("Screenshot saved and copied") if copied else tr("Screenshot saved")


def _detail(image: QImage, path: Path | None) -> str:
    size = _pixels(image.size())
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
