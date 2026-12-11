"""What the tests of the image editor and its ink share."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QImage, QMouseEvent
from PySide6.QtWidgets import QApplication, QVBoxLayout

from snipux.annotate import AnnotationTools
from snipux.marks import MarkStore
from snipux.review.canvas import ImageCanvas
from snipux.winchrome import WinWindow


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def make_image(width=800, height=600) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(0x336699)
    return image


def _press(widget, x, y):
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent, QPointF
    return QMouseEvent(
        QEvent.Type.MouseButtonPress, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )


def _move(widget, x, y):
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent, QPointF
    return QMouseEvent(
        QEvent.Type.MouseMove, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )


def _release(widget, x, y):
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent, QPointF
    return QMouseEvent(
        QEvent.Type.MouseButtonRelease, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )


class BarWindow(AnnotationTools, WinWindow):
    """A window with the floating bar over a picture, as the player has it.
    The image editor has the tool rail instead (test_review_toolrail.py)."""

    def __init__(self, image: QImage | None = None):
        super().__init__("bar", size=(1020, 700))
        self._store = MarkStore(self)
        self._canvas = ImageCanvas(image if image is not None else make_image(), self._store)
        QVBoxLayout(self.body).addWidget(self._canvas)
        self._build_tools()
        self._canvas.resized.connect(self._place_overlays)

    def _place_overlays(self) -> None:
        self._place_bar()
        self.hint.sync()

    def _copy_document(self) -> None:
        pass

    def _save_document(self) -> None:
        pass

    def keyPressEvent(self, event) -> None:
        if not self._handle_tool_key(event):
            super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._hide_menus()
        self._place_overlays()
