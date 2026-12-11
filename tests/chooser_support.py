"""Building and pressing a chooser on a host of its own. For the
test_chooser_*.py files, whose fixtures are here too.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QSizeF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from snipux.chooser import Chooser


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PySide6 needs a live QApplication to construct any QWidget, even
    # offscreen -- matching the convention in test_overlay.py/test_design.py.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture(autouse=True)
def _no_windows_left_behind():
    # A chooser built without a parent puts its bar up as a window of its
    # own. Left open, it takes the synthetic input of whichever test runs
    # next.
    yield
    for widget in QApplication.topLevelWidgets():
        if widget.isVisible():
            widget.close()


def hosted_chooser(size=(900, 700)) -> tuple[QWidget, Chooser]:
    """A chooser with somewhere to open its dropdown."""
    host = QWidget()
    host.resize(*size)
    chooser = Chooser(host)
    host.show()
    return host, chooser


def click(widget):
    QTest.mouseClick(
        widget, Qt.MouseButton.LeftButton,
        pos=QPoint(widget.width() // 2, widget.height() // 2),
    )


def open_menu(chooser):
    click(chooser.row.area)
    return chooser.menu


def every_mode_available(chooser):
    chooser.set_browser_available(True)
    chooser.set_active_window_available(True)
    chooser.set_scroll_available(True)
    chooser.set_last_region(QSizeF(640, 480))
