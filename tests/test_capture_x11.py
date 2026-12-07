"""Capturing on X11."""

import os
import shutil
import subprocess
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPointF, QRect, QSizeF
from PySide6.QtWidgets import QApplication

from snipux import app
from snipux.capture import Frame, screens as capture_screens
from snipux.capture.builders import build_x11_registry
from snipux.capture.qt_native import QtNativeX11Backend
from snipux.capture.x11_tools import ImportBackend, MaimBackend, ScrotBackend

from capture_fakes import FakeQGuiApplication, FakeScreen, placeholder_png_writer


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # QPixmap/QPainter (used by the Qt-native X11 backend and its test
    # doubles below) crash without a live QGuiApplication, even offscreen —
    # unlike plain QImage, which the rest of this file uses fine without one.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestQtNativeX11Backend:
    def test_is_available_only_under_x11(self, monkeypatch):
        backend = QtNativeX11Backend()

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.is_available() is True

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.is_available() is False

    def test_unavailable_reason_matches_availability(self, monkeypatch):
        backend = QtNativeX11Backend()

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.unavailable_reason() is None

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.unavailable_reason() == "not an X11 session"

    def test_capture_covers_the_union_of_all_screens(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        screens = [
            FakeScreen(QRect(0, 0, 100, 50)),
            FakeScreen(QRect(100, 0, 80, 50)),
        ]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        frame = QtNativeX11Backend().capture()

        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(180, 50)
        assert frame.image.width() == 180
        assert frame.image.height() == 50
        assert not frame.image.isNull()

    def test_capture_uses_the_primary_screens_ratio_not_each_screens_own(self, monkeypatch):
        # Locks in the "one session-wide ratio" design from PLAN.md's
        # review point 1: the second screen's own 1x ratio must not leak
        # into compositing just because it differs from the primary's.
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        screens = [
            FakeScreen(QRect(0, 0, 100, 50), ratio=2.0),
            FakeScreen(QRect(100, 0, 100, 50), ratio=1.0),
        ]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        frame = QtNativeX11Backend().capture()

        # Virtual desktop is 200x50 logical; at the primary's 2x ratio the
        # composited image should be uniformly 400x100.
        assert frame.image.width() == 400
        assert frame.image.height() == 100


class TestShellOutX11Backends:
    BACKENDS = [
        (MaimBackend, "maim"),
        (ImportBackend, "import"),
        (ScrotBackend, "scrot"),
    ]

    @pytest.mark.parametrize("backend_cls,binary", BACKENDS)
    def test_unavailable_when_binary_missing(self, monkeypatch, backend_cls, binary):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(shutil, "which", lambda b: None)

        backend = backend_cls()

        assert backend.is_available() is False
        assert binary in backend.unavailable_reason()

    @pytest.mark.parametrize("backend_cls,binary", BACKENDS)
    def test_unavailable_off_x11_even_with_binary_present(self, monkeypatch, backend_cls, binary):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(shutil, "which", lambda b: f"/usr/bin/{b}")

        backend = backend_cls()

        assert backend.is_available() is False
        assert backend.unavailable_reason() == "not an X11 session"

    @pytest.mark.parametrize("backend_cls,binary", BACKENDS)
    def test_available_when_x11_and_binary_present(self, monkeypatch, backend_cls, binary):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(shutil, "which", lambda b: f"/usr/bin/{b}")

        assert backend_cls().is_available() is True
        assert backend_cls().unavailable_reason() is None

    @pytest.mark.parametrize("backend_cls,binary", BACKENDS)
    def test_capture_invokes_the_expected_binary_and_returns_a_frame(
        self, monkeypatch, backend_cls, binary
    ):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        recorded_argv = []

        def fake_run(argv, **kwargs):
            recorded_argv.append(argv)
            return placeholder_png_writer()(argv, **kwargs)

        monkeypatch.setattr(subprocess, "run", fake_run)

        frame = backend_cls().capture()

        assert recorded_argv[0][0] == binary
        assert recorded_argv[0][-1] != binary  # a real path argument, not just the binary
        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(50, 40)
        assert not frame.image.isNull()

    @pytest.mark.parametrize("backend_cls,binary", BACKENDS)
    def test_capture_raises_when_the_tool_exits_nonzero(self, monkeypatch, backend_cls, binary):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        def raising_run(argv, **kwargs):
            raise subprocess.CalledProcessError(1, argv)

        monkeypatch.setattr(subprocess, "run", raising_run)

        with pytest.raises(subprocess.CalledProcessError):
            backend_cls().capture()

    def test_capture_cleans_up_its_temp_file_even_on_failure(self, monkeypatch):
        # Regression guard for the finally-block cleanup: a failing run
        # must not leave the temp path behind.
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        seen_paths = []

        def raising_run(argv, **kwargs):
            seen_paths.append(argv[-1])
            raise subprocess.CalledProcessError(1, argv)

        monkeypatch.setattr(subprocess, "run", raising_run)

        with pytest.raises(subprocess.CalledProcessError):
            MaimBackend().capture()

        assert not os.path.exists(seen_paths[0])


class TestX11RegistryOrdering:
    def test_registers_backends_in_the_required_order(self):
        registry = build_x11_registry()

        assert [backend.name() for backend in registry] == [
            "qt-native",
            "maim",
            "import",
            "scrot",
        ]


class TestX11RegistryFailover:
    def test_capture_falls_through_past_failing_backends(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(shutil, "which", lambda b: f"/usr/bin/{b}")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        monkeypatch.setattr(
            QtNativeX11Backend,
            "capture",
            Mock(side_effect=RuntimeError("qt-native boom")),
        )
        monkeypatch.setattr(
            MaimBackend, "capture", Mock(side_effect=RuntimeError("maim boom"))
        )
        monkeypatch.setattr(subprocess, "run", placeholder_png_writer())

        registry = build_x11_registry()
        frame = registry.capture()

        assert isinstance(frame, Frame)
