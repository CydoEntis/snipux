"""Stand-ins the platform tests share."""

import subprocess
from types import SimpleNamespace

from PySide6.QtGui import QGuiApplication

from snipux import capture
from snipux.platform import linux


class FakeScreen:
    """Just the two rects `reserved_top` reads off a `QScreen`."""

    def __init__(self, geometry, available=None, name=""):
        self._geometry = geometry
        self._available = available if available is not None else geometry
        self._name = name

    def geometry(self):
        return self._geometry

    def availableGeometry(self):
        return self._available

    def name(self):
        return self._name


def linux_platform(monkeypatch, *, session="x11", qt_platform="xcb", xprop=None):
    monkeypatch.setattr(capture, "detect_session_type", lambda: session)
    monkeypatch.setattr(QGuiApplication, "platformName", staticmethod(lambda: qt_platform))
    if xprop is not None:
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: SimpleNamespace(stdout=xprop),
        )
    return linux.LinuxPlatform()
