"""Remembering what is clicked and pressed while something is recorded."""

from __future__ import annotations

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QRectF
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

from snipux import platform, setup_desktop
from snipux.app.recorder.clock import RecordingClock
from snipux.app.recorder.landing import RecordingLander
from snipux.app.recorder.taps import TapWatch
from snipux.platform.base.inputwatch import Button, Clicked, InputWatch, Pressed
from snipux.recording.taps import Tap, session_taps

RECT = QRectF(100, 100, 400, 200)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _none_yet():
    yield
    session_taps._taps.clear()


class Watch(InputWatch):
    def __init__(self):
        self.next, self.closed = [], False

    def poll(self):
        told, self.next = self.next, []
        return told

    def close(self):
        self.closed = True


class Clock(RecordingClock):
    now = 2.5

    @property
    def elapsed(self):
        return self.now


@pytest.fixture
def watch(monkeypatch):
    watch = Watch()
    monkeypatch.setattr(platform.current, "watch_input", lambda: watch)
    monkeypatch.setattr(QApplication, "topLevelAt", staticmethod(lambda _at: None))
    monkeypatch.setattr(setup_desktop, "load_recording_clicks", lambda: True)
    monkeypatch.setattr(setup_desktop, "load_recording_keys", lambda: True)
    return watch


@pytest.fixture
def taps(watch):
    screens = Mock(geometries=lambda: [QRectF(0, 0, 800, 600), QRectF(800, 0, 800, 600)])
    taps = TapWatch(Clock(), screens)
    yield taps
    taps.stop()


def happen(taps, watch, monkeypatch, what, at=(200, 150)):
    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda: QPoint(*at)))
    watch.next = [what]
    taps._input._poll()


def test_where_in_what_is_recorded_and_when(taps, watch, monkeypatch, tmp_path):
    taps.start(RECT)
    happen(taps, watch, monkeypatch, Clicked(Button.LEFT))
    happen(taps, watch, monkeypatch, Clicked(Button.LEFT), at=(20, 20))
    happen(taps, watch, monkeypatch, Pressed("Ctrl+S"))
    taps.stop()
    taps.keep(tmp_path / "clip.mp4")

    assert watch.closed
    assert session_taps.of(tmp_path / "clip.mp4") == [
        Tap(2.5, (0.25, 0.25)), Tap(2.5, keys="Ctrl+S"),
    ]


def test_everything_is_recorded(taps, watch, monkeypatch):
    taps.start(None)
    happen(taps, watch, monkeypatch, Clicked(Button.LEFT), at=(800, 300))

    assert taps._taps == [Tap(2.5, (0.5, 0.5))]


def test_not_while_it_is_paused(taps, watch, monkeypatch):
    taps.start(RECT)
    taps._clock.pause()
    happen(taps, watch, monkeypatch, Clicked(Button.LEFT))
    happen(taps, watch, monkeypatch, Pressed("Ctrl+S"))

    assert taps._taps == []


@pytest.mark.parametrize("clicks, keys, kept", [
    (True, False, [Tap(2.5, (0.25, 0.25))]), (False, True, [Tap(2.5, keys="Ctrl+S")]),
])
def test_only_what_settings_says(taps, watch, monkeypatch, clicks, keys, kept):
    monkeypatch.setattr(setup_desktop, "load_recording_clicks", lambda: clicks)
    monkeypatch.setattr(setup_desktop, "load_recording_keys", lambda: keys)
    taps.start(RECT)
    happen(taps, watch, monkeypatch, Clicked(Button.LEFT))
    happen(taps, watch, monkeypatch, Pressed("Ctrl+S"))

    assert taps._taps == kept


def test_nothing_is_watched_for_neither(taps, monkeypatch):
    monkeypatch.setattr(setup_desktop, "load_recording_clicks", lambda: False)
    monkeypatch.setattr(setup_desktop, "load_recording_keys", lambda: False)
    taps.start(RECT)

    assert not taps._input.sees


def test_shortcuts_are_off_until_asked_for(tmp_path):
    assert setup_desktop.load_recording_clicks(tmp_path) is True
    assert setup_desktop.load_recording_keys(tmp_path) is False

    setup_desktop.save_recording_clicks(False, tmp_path)
    setup_desktop.save_recording_keys(True, tmp_path)
    assert setup_desktop.load_recording_clicks(tmp_path) is False
    assert setup_desktop.load_recording_keys(tmp_path) is True


def test_the_editor_that_opens_by_itself_has_them(taps, watch, monkeypatch, tmp_path):
    monkeypatch.setattr(setup_desktop, "load_recording_folder", lambda: tmp_path)
    taken = tmp_path / "taken.mp4"
    taken.write_bytes(b"recording")
    had = []
    editors = Mock(open_player=lambda path: had.extend(session_taps.of(path)))
    taps.start(RECT)
    happen(taps, watch, monkeypatch, Clicked(Button.LEFT))

    RecordingLander(Mock(), Mock(), editors, taps).land(str(taken), "open")

    assert had == [Tap(2.5, (0.25, 0.25))]
