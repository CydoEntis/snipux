"""The card: a small window of its own that never takes the keyboard."""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QWidget

from snipux.i18n import tr
from snipux.rail import RailButton, Surface, motion

from .content import CardAction, CardContent
from .parts import Thumbnail, Title

SHOWN_MS = 5000
AFTER_ACTION_MS = 2500
EDGE = 20           # between the card and the edges of the usable area
_SLIDE = motion.SLIDE.dx
_PAD = 8
_SPACING = 10
_RADIUS = 12
_DISMISS = 28


class ResultCard(QWidget):
    """The window is wider than the card by what the card slides in from:
    only its content can be animated, since no compositor but Windows' and
    X11's lets a program move its own window."""

    closed = Signal()

    def __init__(self, content: CardContent):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._content: CardContent | None = content
        self._left_ms = SHOWN_MS
        self._hovered = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.close)
        self._build(content)
        self.resize(self.surface.width() + _SLIDE, self.surface.height())
        motion.hold(self.surface, motion.SLIDE)

    def _build(self, content: CardContent) -> None:
        self.surface = Surface(
            self, ground="card", radius=_RADIUS, padding=_PAD, spacing=_SPACING
        )
        self.thumbnail = self.surface.add(Thumbnail(content.picture, content.duration))
        self.thumbnail.clicked.connect(self._open)
        self.title = self.surface.add(Title(content.title))
        self.buttons: list[RailButton] = []
        for action in content.actions:
            button = self.surface.add(RailButton(action.icon, action.tip))
            button.clicked.connect(partial(self._run, action))
            self.buttons.append(button)
        self.dismiss = self.surface.add(RailButton("close", tr("Dismiss"), size=_DISMISS))
        self.dismiss.clicked.connect(self.close)
        self.surface.adjustSize()

    def rect_in(self, usable: QRectF) -> QRect:
        """Where the window goes for the card to sit bottom-right of
        `usable` (logical, virtual-desktop)."""
        card: QSize = self.surface.size()
        return QRect(
            round(usable.right()) - EDGE - card.width(),
            round(usable.bottom()) - EDGE - card.height(),
            self.width(), self.height(),
        )

    def start(self) -> None:
        """Once it is on screen: slide in, and start counting."""
        motion.appear(self.surface, motion.SLIDE)
        self._count(SHOWN_MS)

    def done(self, title: str) -> None:
        """Something was done with it: say what, offer nothing more, and go
        shortly."""
        self.title.set_text(title)
        for button in self.buttons:
            button.hide()
            button.setParent(None)
        self.buttons = []
        self.surface.adjustSize()
        self.surface.move(self.width() - _SLIDE - self.surface.width(), 0)
        self._count(AFTER_ACTION_MS)

    def set_picture(self, picture: QImage) -> None:
        self.thumbnail.set_picture(picture)

    def _count(self, ms: int) -> None:
        self._left_ms = ms
        if not self._hovered:
            self.timer.start(ms)

    def _run(self, action: CardAction) -> None:
        action.run(self)

    def _open(self) -> None:
        content = self._content
        if content is not None and content.on_open is not None:
            content.on_open()
            self.close()

    def enterEvent(self, event) -> None:
        self._hovered = True
        if self.timer.isActive():
            # A coarse timer can report more left than it was started with.
            self._left_ms = min(self._left_ms, self.timer.remainingTime())
            self.timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.timer.start(self._left_ms)
        super().leaveEvent(event)

    def closeEvent(self, event) -> None:
        self.timer.stop()
        # The actions hold the picture, full size for one that is in no file.
        self._content = None
        super().closeEvent(event)
        self.closed.emit()
