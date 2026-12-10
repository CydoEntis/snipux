"""The camera bubble: a round window of the user's face, on top of what is
being recorded so that it is recorded too.

Unlike the recording bar and the region outline, nothing here asks
`Platform.exclude_from_capture`, on purpose: the bubble exists to be in the
video.

Wayland lets a program neither place its own window nor keep it on top, so
there the compositor decides where the bubble opens and other windows can
cover it. Dragging still works everywhere, through `startSystemMove`, which
is the compositor moving the window rather than the program.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QMenu, QWidget

from snipux.design import tokens
from snipux.i18n import tr

from .painting import paint_bubble

# Sized to what is being recorded: this share of its short side, within these
# logical pixels.
AUTO_SIZE = "auto"
_AUTO_SHARE = 0.24
_AUTO_SMALLEST, _AUTO_LARGEST = 72, 140
_AUTO_UNKNOWN = 100


class CameraBubble(QWidget):
    """Says what the user asked of it; the caller decides what that means
    and whether to remember it."""

    size_chosen = Signal(str)
    mirror_toggled = Signal(bool)
    turned_off = Signal()

    def __init__(self, size: str, *, mirrored: bool):
        super().__init__()
        # `Tool` keeps it out of the taskbar and lets the window manager
        # stack it over the overlay, as the recording bar needs it to.
        # `WindowDoesNotAcceptFocus`: the overlay behind it keeps the
        # keyboard while a recording is armed (Enter starts, Esc cancels),
        # and dragging the bubble must not take that away.
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(tr("Snipux camera"))
        self.setToolTip(tr("Drag to move. Right-click for size."))
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self._image: QImage | None = None
        self._mirrored = mirrored
        self._size = size
        # The short side of what is being recorded, which "auto" is sized to.
        self._short_side: float | None = None
        # Where a drag grabbed it, relative to its top-left, while one is
        # done by hand (see `mousePressEvent`).
        self._drag_from: QPoint | None = None
        self.setFixedSize(diameter_of(size), diameter_of(size))

    @property
    def size_name(self) -> str:
        return self._size

    @property
    def is_mirrored(self) -> bool:
        return self._mirrored

    def set_frame(self, image: QImage) -> None:
        self._image = image
        self.update()

    def set_mirrored(self, mirrored: bool) -> None:
        self._mirrored = mirrored
        self.update()

    def set_size(self, size: str) -> None:
        """Grow or shrink about its centre, so it stays over what the user
        put it over."""
        self._size = size
        self._resize_about_centre()

    def fit_to(self, recorded: QRectF) -> None:
        """What is being recorded is now `recorded`. Only "auto" changes
        with it."""
        self._short_side = min(recorded.width(), recorded.height())
        self._resize_about_centre()

    def _resize_about_centre(self) -> None:
        diameter = diameter_of(self._size, self._short_side)
        if diameter == self.width():
            return
        centre = QRectF(self.geometry()).center()
        self.setFixedSize(diameter, diameter)
        self.move(QPoint(round(centre.x() - diameter / 2), round(centre.y() - diameter / 2)))
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        paint_bubble(painter, QRectF(self.rect()), self._image, mirrored=self._mirrored)
        painter.end()

    # -- moving it ---------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        # The compositor first: on Wayland it is the only way a window
        # moves at all. By hand only where it refuses, as the offscreen
        # platform the tests run on does.
        handle = self.windowHandle()
        if handle is not None and handle.startSystemMove():
            return
        self._drag_from = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None:
            self.move(event.globalPosition().toPoint() - self._drag_from)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_from = None
        super().mouseReleaseEvent(event)

    # -- its menu ------------------------------------------------------------

    def contextMenuEvent(self, event) -> None:
        self.build_menu().exec(event.globalPos())

    def build_menu(self) -> QMenu:
        """Split from `contextMenuEvent` so a test can choose from it without
        `QMenu.exec`, which waits for a click no offscreen test makes."""
        menu = QMenu(self)
        sizes = [(AUTO_SIZE, tr("Auto"), 0), *tokens.CAMERA_BUBBLE_SIZES]
        for identifier, label, _diameter in sizes:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(identifier == self._size)
            action.triggered.connect(
                lambda _checked, chosen=identifier: self.size_chosen.emit(chosen)
            )
        menu.addSeparator()
        mirror = menu.addAction(tr("Mirror"))
        mirror.setCheckable(True)
        mirror.setChecked(self._mirrored)
        mirror.triggered.connect(self.mirror_toggled)
        menu.addSeparator()
        menu.addAction(tr("Turn off camera"), self.turned_off.emit)
        return menu


def diameter_of(size: str, short_side: float | None = None) -> int:
    """A size's diameter in logical pixels. "auto", and a size nobody knows,
    goes by `short_side` of what is being recorded."""
    diameters = {identifier: d for identifier, _label, d in tokens.CAMERA_BUBBLE_SIZES}
    if size in diameters:
        return diameters[size]
    if short_side is None:
        return _AUTO_UNKNOWN
    return max(_AUTO_SMALLEST, min(_AUTO_LARGEST, round(short_side * _AUTO_SHARE)))
