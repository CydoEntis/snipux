"""A recording once it is over: saving, then what was produced -- on the
result card where there can be one, and otherwise on the bar."""

from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, QSizeF, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QImageReader

from snipux import design, history, output
from snipux.app.editors import EditorWindows
from snipux.app.notices import Notices
from snipux.app.openable import editor_for
from snipux.app.recents.saves import RecentSaves
from snipux.app.recorder.bar import BarHost
from snipux.app.recorder.placement import screen_for, usable_area_for
from snipux.app.screens import Screens
from snipux.history.poster import Posters
from snipux.i18n import tr
from snipux.resultcard import Answer, CardAction, CardContent, ResultCard, ResultCards


_DISCARDED_MS = 1700


class TakeCard:
    """The result card for a recording."""

    def __init__(
        self,
        cards: ResultCards,
        editors: EditorWindows,
        saves: RecentSaves,
        notices: Notices,
    ):
        self._cards = cards
        self._editors = editors
        self._saves = saves
        self._notices = notices
        self._posters: Posters | None = None

    def available(self) -> bool:
        return self._cards.available()

    def show(
        self, landed: Path, elapsed: str, *, copied: bool, near: QRectF | None,
        title: str = "",
    ) -> bool:
        """`copied` says the file is a temporary one that the clipboard
        points at, so there is no folder worth showing."""
        title = title or (tr("Recording copied") if copied else tr("Recording saved"))
        picture = history.saved_thumbnail(landed)
        size = _picture_size(landed)
        content = CardContent(
            title,
            picture,
            detail=_take_detail(landed, elapsed, size),
            duration=elapsed,
            actions=self._actions(landed, copied),
            on_open=partial(self._open, landed),
            drag=partial(history.drag_out, landed),
            spoken=f"{title}, {elapsed}",
        )
        card = self._cards.show(content, near)
        if card is None:
            return False
        if picture is None:
            self._find_a_picture(landed, elapsed, card)
        return True

    def show_opened(self, landed: Path) -> bool:
        """It went straight to the trim editor."""
        content = CardContent(
            tr("Opened in Edit"), history.saved_thumbnail(landed),
            detail=landed.name, duration="",
        )
        return self._cards.show(content) is not None

    def _actions(self, landed: Path, copied: bool) -> tuple[CardAction, ...]:
        actions = [CardAction("copy", tr("Copy file"), partial(self._copy, landed), done=tr("Copied"))]
        if not copied:
            actions.append(CardAction(
                "folder", tr("Open folder"), partial(self._show_folder, landed)
            ))
        actions.append(CardAction(
            "trash", tr("Discard"), partial(self._discard, landed), icon_only=True
        ))
        return tuple(actions)

    def _open(self, landed: Path) -> None:
        """To be trimmed. A GIF has no editor here, so it goes to whatever
        shows one."""
        if editor_for(landed) == "video":
            self._editors.open_path(landed)
        else:
            self._saves.open(landed)

    def _copy(self, landed: Path, card: ResultCard) -> None:
        output.copy_file_to_clipboard(landed)
        card.answer("copy", Answer.DONE)

    def _show_folder(self, landed: Path, card: ResultCard) -> None:
        folder = QUrl.fromLocalFile(str(landed.parent))
        card.leave_for("folder", partial(QDesktopServices.openUrl, folder))

    def _discard(self, landed: Path, card: ResultCard) -> None:
        # Windows will not delete a file the poster's player has open.
        if self._posters is not None:
            self._posters.stop()
        try:
            landed.unlink(missing_ok=True)
        except OSError as exc:
            self._notices.say(tr("Could not discard the recording: {error}", error=exc))
            card.close()
            return
        card.done(tr("Discarded"), "trash")

    def _find_a_picture(self, landed: Path, elapsed: str, card: ResultCard) -> None:
        """A recording's first frame takes a moment to decode, and its size
        is only known then."""
        if self._posters is not None:
            self._posters.stop()
        self._posters = Posters()

        def sized(_path: Path, size: QSize) -> None:
            if card in self._cards.cards:
                card.set_detail(_take_detail(landed, elapsed, size))

        def made() -> None:
            picture = history.saved_thumbnail(landed)
            if picture is not None and card in self._cards.cards:
                card.set_picture(picture)

        self._posters.sized.connect(sized)
        self._posters.made.connect(made)
        self._posters.make([landed])


class FinishedBar:
    """A top-centred summary of what was produced, with a way to bin it.

    The handoff's stage 6 asks the user to confirm a destination here. This
    does not: the destination was chosen before recording started, and asking
    again is a click in the middle of record, stop, paste. What is worth
    keeping is the other half: seeing what you got, and being able to throw
    away a bad take without going to find the file.
    """

    def __init__(self, bar: BarHost, screens: Screens, notices: Notices):
        self._bar = bar
        self._screens = screens
        self._notices = notices
        # The file the bar is describing, so Discard has something to remove
        # once there is no recording left to stop.
        self.landed: Path | None = None
        self._linger: QTimer | None = None
        # Given once the app has somewhere to show cards.
        self.card: TakeCard | None = None

    @property
    def is_showing(self) -> bool:
        return self._linger is not None

    def show_saving(self) -> None:
        """Put "Saving…" on the bar, on screen, before the backend's stop.

        An inline `stop()` blocks this thread until the file is finished,
        and nothing paints while it does, so whatever the bar reads when
        the call begins is what it reads until it ends -- and that was the
        running clock beside a Stop button that had already been pressed.
        That is tens of milliseconds on Windows (measured). The Linux
        recorders, which can take seconds, stop on a worker instead and this
        is what the bar reads throughout.
        """
        bar = self._bar.widget
        if bar is None:
            return
        bar.set_saving()
        self._bar.reposition()
        # repaint(), not update(): update() only schedules a paint for the
        # next turn of the event loop, and the next turn is after stop().
        # The layout is activated first for the same reason -- the controls
        # the new state shows are otherwise placed by a queued event.
        bar.layout().activate()
        bar.repaint()

    def show(self, landed: Path, elapsed: str, *, copied: bool = False) -> None:
        """Say what landed, for `DONE_LINGER_MS`.

        Copy leaves the file in the temp dir and puts a *reference* on the
        clipboard, so the summary says "copied" rather than naming a
        container the user cannot go and find. Discard still means what it
        says there: the clipboard entry it leaves behind pastes nothing.

        Where the result card can be shown it says all this instead, and the
        bar goes.
        """
        if self._show_card(landed, elapsed, copied):
            return
        bar = self._bar.widget
        if bar is None:
            return
        # Asked before the summary changes the bar's width.
        screen = screen_for(QRectF(bar.geometry()), self._screens.geometries())
        tail = tr("copied") if copied else landed.suffix.lstrip(".") or tr("video")
        size = _size_text(landed)
        self.landed = landed
        bar.set_done(f"{elapsed} · {size} · {tail}")
        bar.adjustSize()
        if screen is not None:
            # Away from the recorded region: once Stop has been pressed this
            # is a completion notification, not region controls.
            usable = usable_area_for(screen)
            self._bar.anchor = QPointF(
                usable.center().x(),
                usable.top() + 12 + bar.height() / 2,
            )
        self._bar.reposition()
        self._close_after(design.tokens.FlowMetric.DONE_LINGER_MS)

    def _close_after(self, ms: int) -> None:
        self._linger = QTimer()
        self._linger.setSingleShot(True)
        self._linger.timeout.connect(self.close)
        self._linger.start(ms)

    def _show_card(self, landed: Path, elapsed: str, copied: bool) -> bool:
        if self.card is None or not self.card.available():
            return False
        anchor = self._bar.anchor
        near = None if anchor is None else QRectF(anchor, QSizeF(1, 1))
        if not self.card.show(landed, elapsed, copied=copied, near=near):
            return False
        self.close()
        return True

    def show_discarded(self) -> None:
        """Say so on the bar that was recording, briefly, or as a notice
        where there is no bar."""
        if self._bar.widget is None or self._bar.rail is not None:
            self._notices.say(tr("Recording discarded."))
            return
        self._bar.widget.set_discarded(tr("Recording discarded"))
        self._bar.reposition()
        self._close_after(_DISCARDED_MS)

    def discard(self) -> None:
        """Delete the file itself, rather than leave the user to find it."""
        landed = self.landed
        if landed is None:
            return
        try:
            landed.unlink(missing_ok=True)
        except OSError as exc:  # noqa: BLE001 - reported, not swallowed
            self._notices.say(tr("Could not discard the recording: {error}", error=exc))
        else:
            self._notices.say(tr("Recording discarded: {name}", name=landed.name))
        self.close()

    def close(self) -> None:
        """Take the bar down and forget what it was describing."""
        if self._linger is not None:
            self._linger.stop()
            self._linger = None
        self._bar.close()
        self.landed = None


def _picture_size(landed: Path) -> QSize | None:
    """Read from the file's header, which Qt can do for a GIF and not for a
    video."""
    size = QImageReader(str(landed)).size()
    return size if size.isValid() else None


def _take_detail(landed: Path, elapsed: str, size: QSize | None) -> str:
    pixels = "" if size is None else f"{size.width()} × {size.height()}"
    kind = landed.suffix.lstrip(".").upper()
    return " · ".join(filter(None, (elapsed, pixels, kind)))


def _size_text(path: Path) -> str:
    try:
        return tr("{size} MB", size=f"{path.stat().st_size / (1024 * 1024):.1f}")
    except OSError:
        # The file landed and then went; say so rather than showing a
        # size that would be a guess.
        return tr("size unknown")
