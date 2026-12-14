"""Capturing on KDE Plasma through KWin's ScreenShot2 service, with the
session bus faked: the call, the pixels down the pipe, and a refusal."""

import os
from unittest.mock import Mock

import jeepney
import pytest
from PySide6.QtCore import QPointF, QRect, QSizeF
from PySide6.QtGui import QColor, QImage, qRgb
from jeepney import HeaderFields

from snipux import dbus, log
from snipux.capture import screens as capture_screens
from snipux.capture.builders import build_wayland_registry
from snipux.capture.grim import GrimBackend
from snipux.capture.kwin import KWinRefused, KWinScreenShotBackend
from snipux.capture.portal import PortalScreenshotBackend

from capture_fakes import FakeQGuiApplication, FakeScreen, make_frame

# 4x2 pixels of QImage.Format_RGB32, rows of 16 bytes.
_WIDTH, _HEIGHT, _STRIDE = 4, 2, 16


def _pixels() -> bytes:
    image = QImage(_WIDTH, _HEIGHT, QImage.Format.Format_RGB32)
    image.fill(qRgb(200, 100, 50))
    return bytes(image.constBits())[: _STRIDE * _HEIGHT]


def _results(**changes):
    results = {
        "type": ("s", "raw"),
        "width": ("u", _WIDTH),
        "height": ("u", _HEIGHT),
        "stride": ("u", _STRIDE),
        "format": ("u", QImage.Format.Format_RGB32.value),
    }
    results.update(changes)
    return results


def _answer(results=None, data=None):
    """What KWin does with a call: writes the pixels into the pipe it was
    handed, and answers with their description."""

    def reply(message, timeout=None):
        os.write(message.body[1], _pixels() if data is None else data)
        answer = Mock(body=(results or _results(),))
        answer.header.message_type = jeepney.MessageType.method_return
        return answer

    return reply


def _refusal(message, timeout=None):
    answer = Mock(body=("The process is not authorized to take a screenshot",))
    answer.header.message_type = jeepney.MessageType.error
    answer.header.fields = {HeaderFields.error_name: "org.kde.KWin.ScreenShot2.Error.NoAuthorized"}
    return answer


@pytest.fixture
def plasma(monkeypatch):
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setattr(
        capture_screens, "QGuiApplication",
        FakeQGuiApplication([FakeScreen(QRect(0, 0, 2, 1), ratio=2.0)]),
    )


def _connect(monkeypatch, *replies):
    connection = Mock()
    answers = iter(replies)
    connection.send_and_get_reply = Mock(
        side_effect=lambda message, timeout=None: next(answers)(message, timeout)
    )
    opened = []

    def open_connection(bus="SESSION", enable_fds=False):
        opened.append(enable_fds)
        return connection

    monkeypatch.setattr(dbus, "open_dbus_connection", open_connection)
    return connection, opened


class TestWhereItAnswers:
    def test_only_on_plasmas_wayland_session(self, monkeypatch, plasma):
        assert KWinScreenShotBackend().is_available()

        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
        assert KWinScreenShotBackend().unavailable_reason() == "not a KDE Plasma session"

        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert KWinScreenShotBackend().unavailable_reason() == "not a Wayland session"

    def test_a_scrolling_screenshot_may_use_it(self, plasma):
        backend = KWinScreenShotBackend()

        assert backend.is_unnoticed()
        assert not backend.needs_ui_thread()

    def test_it_is_tried_first_and_the_portal_after_it(self):
        names = [backend.name() for backend in build_wayland_registry()]

        assert names[0] == "kwin-screenshot"
        assert names.index("portal") > 0


class TestTheCall:
    def test_the_whole_workspace_comes_back_from_the_pipe(self, monkeypatch, plasma):
        connection, opened = _connect(monkeypatch, _answer())

        frame = KWinScreenShotBackend().capture()

        assert frame.image.size().toTuple() == (_WIDTH, _HEIGHT)
        assert frame.image.pixel(3, 1) == qRgb(200, 100, 50)
        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(2, 1)
        assert opened == [True]
        assert connection.close.called

    def test_it_asks_for_the_densest_scale_and_no_pointer(self, monkeypatch, plasma):
        connection, _opened = _connect(monkeypatch, _answer())

        KWinScreenShotBackend().capture()

        message = connection.send_and_get_reply.call_args.args[0]
        fields = message.header.fields
        assert fields[HeaderFields.member] == "CaptureWorkspace"
        assert fields[HeaderFields.path] == "/org/kde/KWin/ScreenShot2"
        assert fields[HeaderFields.signature] == "a{sv}h"
        options = message.body[0]
        assert options["native-resolution"] == ("b", True)
        assert options["include-cursor"] == ("b", False)

    def test_too_few_pixels_is_an_error_not_a_garbled_image(self, monkeypatch, plasma):
        _connect(monkeypatch, _answer(data=b"\x00" * 5))

        with pytest.raises(RuntimeError, match="expected"):
            KWinScreenShotBackend().capture()

    def test_an_image_kind_it_does_not_know_is_an_error(self, monkeypatch, plasma):
        _connect(monkeypatch, _answer(results=_results(type=("s", "png"))))

        with pytest.raises(RuntimeError, match="unexpected image type"):
            KWinScreenShotBackend().capture()


class TestARefusal:
    def test_the_entry_is_written_and_kwin_asked_again(self, monkeypatch, plasma):
        connection, _opened = _connect(monkeypatch, _refusal, _answer())
        granted = Mock(return_value=True)

        frame = KWinScreenShotBackend(on_denied=granted).capture()

        assert not frame.image.isNull()
        assert granted.call_count == 1
        assert connection.send_and_get_reply.call_count == 2

    def test_nothing_changed_is_not_asked_again_and_says_why_once(self, monkeypatch, plasma):
        _connect(monkeypatch, _refusal, _refusal)
        notes = []
        monkeypatch.setattr(log, "note", lambda text, **_kw: notes.append(text))
        backend = KWinScreenShotBackend(on_denied=lambda: False)

        for _attempt in range(2):
            with pytest.raises(KWinRefused):
                backend.capture()

        assert len(notes) == 1
        assert "portal" in notes[0] and "not authorized" in notes[0]

    def test_the_portal_takes_the_snip_instead(self, monkeypatch, plasma):
        _connect(monkeypatch, _refusal)
        monkeypatch.setattr(log, "note", lambda *_a, **_kw: None)
        monkeypatch.setattr(PortalScreenshotBackend, "capture", lambda self: make_frame())
        # grim, where it is installed, would answer before the portal does.
        monkeypatch.setattr(GrimBackend, "is_available", lambda self: False)

        frame = build_wayland_registry(lambda: False).capture()

        assert frame.image.size().toTuple() == (200, 100)


class TestWhatKWinSends:
    def test_kwin_6_8s_rgbx_comes_out_as_every_other_backends_format(self, monkeypatch, plasma):
        image = QImage(_WIDTH, _HEIGHT, QImage.Format.Format_RGBX8888)
        image.fill(QColor(10, 20, 30))
        data = bytes(image.constBits())[: image.bytesPerLine() * _HEIGHT]
        results = _results(
            format=("u", QImage.Format.Format_RGBX8888.value),
            stride=("u", image.bytesPerLine()),
        )
        _connect(monkeypatch, _answer(results=results, data=data))

        frame = KWinScreenShotBackend().capture()

        assert frame.image.format() == QImage.Format.Format_RGB32
        assert frame.image.pixel(0, 0) == qRgb(10, 20, 30)

    def test_snipuxs_own_windows_stay_in_the_picture(self, monkeypatch, plasma):
        connection, _opened = _connect(monkeypatch, _answer())

        KWinScreenShotBackend().capture()

        options = connection.send_and_get_reply.call_args.args[0].body[0]
        assert options["hide-caller-windows"] == ("b", False)
