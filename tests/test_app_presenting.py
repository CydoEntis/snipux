"""A window is seen once there is something in it."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from review_support import qapp  # noqa: F401
from snipux.app import windows


class _Skin(QObject):
    drawn = Signal()
    is_seen = False


@pytest.fixture
def window(qapp, monkeypatch):  # noqa: F811
    monkeypatch.setattr(windows.platform.current, "take_keyboard_focus", lambda _window: None)
    seen = []
    made = QWidget()
    made.setWindowOpacity = seen.append
    made.entis, made.seen = _Skin(), seen
    yield made
    made.close()


def test_not_before_its_page_has_drawn(window):
    windows.present(window)
    assert window.isVisible() and window.seen == [0]

    window.entis.drawn.emit()

    assert window.seen[-1] == 1


def test_one_that_is_up_or_drawn_is_left_alone(window):
    window.entis.is_seen = True
    windows.present(window)
    window.entis.is_seen = False
    windows.present(window)

    assert window.seen == []


def test_it_is_not_waited_for_for_ever(window, monkeypatch):
    monkeypatch.setattr(windows, "_EMPTY_FOR_MS", 100)
    windows.present(window)
    QTest.qWait(300)

    assert window.seen[-1] == 1


def test_a_slow_page_is_waited_for_longer_than_it_may_take():
    from snipux.webui import skin

    assert windows._EMPTY_FOR_MS > skin._PATIENCE_MS
