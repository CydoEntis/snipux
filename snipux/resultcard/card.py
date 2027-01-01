"""One card: the thumbnail, the two lines, the buttons and the time left."""

from __future__ import annotations

from typing import Callable

from PySide6 import QtGui
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAccessible, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from snipux.rail import style

from . import look
from .buttons import ActionButton, ActionRow, Dismiss
from .content import Answer, CardAction, CardContent
from .life import Life
from .parts import Thumbnail
from .words import Detail, Title

SHOWN_MS = 5000
AFTER_DONE_MS = 2500
# For the pressed button to be seen before the card goes.
_HELD_MS = 60
_BAR_H = 2
_BAR_OPACITY = 0.55


class ResultCard(QWidget):
    """A child of the `Deck` it is shown in. Closing it is how it goes."""

    closed = Signal()

    def __init__(self, content: CardContent):
        super().__init__(None)
        self.setFixedSize(look.WIDTH, look.height())
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.life = Life(self)
        self.life.expired.connect(self.close)
        self.life.ticked.connect(self._repaint_bar)
        self._content: CardContent | None = None
        self._closed = False
        self.failed = False
        self._build()
        self.show_content(content)

    def _build(self) -> None:
        self.thumbnail = Thumbnail(self)
        inset = look.PAD - look.THUMB_ROOM
        self.thumbnail.move(inset, (self.height() - self.thumbnail.height()) // 2)
        self.thumbnail.clicked.connect(self._open)
        self.thumbnail.dragged.connect(self._drag)
        left = look.PAD + look.THUMB_W + look.GAP
        self.title = Title(self)
        self.title.move(left, look.PAD + 1)
        self.detail = Detail(self)
        self.detail.move(left, self.title.y() + self.title.height() + look.TITLE_GAP)
        self.actions = ActionRow(self)
        self.actions.move(left, self.height() - look.PAD - look.BUTTON_H)
        self.dismiss = Dismiss(self)
        self.dismiss.move(
            self.width() - look.DISMISS - look.DISMISS_INSET, look.DISMISS_INSET
        )
        self.dismiss.clicked.connect(self.close)
        self.dismiss.hide()

    @property
    def content(self) -> CardContent | None:
        """What it says; None once it has nothing left to do."""
        return self._content

    def action(self, icon: str) -> CardAction | None:
        button = self.actions.button_for(icon)
        return None if button is None else button.action

    @property
    def buttons(self) -> list[ActionButton]:
        return self.actions.buttons

    def show_content(self, content: CardContent) -> None:
        """Say `content`, in place of anything said before, for a full
        life."""
        self._content = content
        self.title.set_text(content.title, ticked=not content.news)
        self.detail.set_text(content.detail)
        self.thumbnail.show_picture(
            content.picture, content.duration,
            opens=content.on_open is not None, drags=content.drag is not None,
        )
        self.failed = content.failed
        self.actions.fill(content.actions, self._run)
        self.setAccessibleName(content.spoken or content.title)
        self.life.start(content.stays_ms or SHOWN_MS)
        if self.isVisible():
            self.announce()

    def answer(self, icon: str, answer: Answer) -> None:
        """Say in the button with `icon` what became of pressing it, and go
        shortly."""
        button = self.actions.button_for(icon)
        if button is not None:
            button.give(answer)
        self.life.start(AFTER_DONE_MS)

    def leave_for(self, icon: str, what: Callable[[], None]) -> None:
        """Do `what`, which takes the user elsewhere, and go. The button with
        `icon` is seen held down meanwhile."""
        self.life.stop()
        button = self.actions.button_for(icon)
        if button is not None:
            button.give(Answer.BUSY)
        what()
        QTimer.singleShot(_HELD_MS, self, self.close)

    def done(self, title: str, icon: str = "") -> None:
        """There is nothing left to do with it: say what happened, in the
        button with `icon` too, and go shortly."""
        self.title.set_text(title)
        pressed = self.actions.button_for(icon)
        if pressed is not None:
            pressed.give(Answer.DONE)
        self.actions.rest_except(pressed)
        self._content = None
        self.thumbnail.show_picture(
            self.thumbnail.picture, self.thumbnail.duration, opens=False, drags=False
        )
        self.life.start(AFTER_DONE_MS)

    def set_picture(self, picture: QImage) -> None:
        self.thumbnail.set_picture(picture)

    def set_detail(self, text: str) -> None:
        self.detail.set_text(text)

    def announce(self) -> None:
        """Tell a screen reader, without interrupting it."""
        # Qt before 6.8 has no such event.
        event = getattr(QtGui, "QAccessibleAnnouncementEvent", None)
        if event is not None and QAccessible.isActive():
            QAccessible.updateAccessibility(event(self, self.accessibleName()))

    def let_go(self) -> None:
        """It is going off screen without the pointer having left it."""
        self.dismiss.hide()
        if not self._closed:
            self.life.release()

    def _run(self, button: ActionButton) -> None:
        if button.answer in (Answer.NONE, Answer.FAILED):
            button.action.run(self)

    def _open(self) -> None:
        content = self._content
        if content is not None and content.on_open is not None:
            self.leave_for("edit", content.on_open)

    def _drag(self) -> None:
        content = self._content
        if content is None or content.drag is None:
            return
        # It must not time out from under the drag.
        self.life.hold()
        content.drag(self.thumbnail)
        if not self.underMouse():
            self.life.release()

    def _repaint_bar(self) -> None:
        self.update(0, self.height() - _BAR_H, self.width(), _BAR_H)

    def enterEvent(self, event) -> None:
        self.life.hold()
        self.dismiss.show()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.let_go()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        event.accept()

    def closeEvent(self, event) -> None:
        self._closed = True
        self.life.stop()
        # The actions hold the picture, full size for one that is in no file.
        self._content = None
        super().closeEvent(event)
        self.closed.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setBrush(look.colour("ground"))
        painter.setPen(QPen(look.colour("ring"), 1))
        painter.drawRoundedRect(box, look.RADIUS, look.RADIUS)
        self._paint_time_left(painter)
        painter.end()

    def _paint_time_left(self, painter: QPainter) -> None:
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), look.RADIUS, look.RADIUS)
        painter.setClipPath(clip)
        painter.setOpacity(_BAR_OPACITY)
        painter.fillRect(
            QRectF(0, self.height() - _BAR_H, self.width() * self.life.share_left(), _BAR_H),
            style.colour("accent"),
        )

