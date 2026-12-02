"""Seeing clicks and shortcuts in other programs, and nothing that is typed."""

from __future__ import annotations

import ctypes
from types import SimpleNamespace

import pytest

from snipux.platform import linux, windows
from snipux.platform.base import inputwatch
from snipux.platform.base.inputwatch import Button, Clicked, Pressed, telling
from snipux.platform.linux import input_watch as x11_watch
from snipux.platform.windows import input_watch as windows_watch


class TestWhatIsTold:
    @pytest.mark.parametrize("down, held, told", [
        ({"S"}, {"Ctrl"}, ["Ctrl+S"]),
        ({"S"}, {"Shift", "Ctrl"}, ["Ctrl+Shift+S"]),
        ({"Enter"}, set(), ["Enter"]),
        ({"F5"}, {"Shift"}, ["Shift+F5"]),
        ({"D"}, {"Super"}, ["Super+D"]),
        # Typing, with or without Shift, is nobody's business.
        ({"S"}, set(), []),
        ({"P", "4"}, {"Shift"}, []),
    ])
    def test_a_shortcut_is_and_typing_is_not(self, down, held, told):
        assert [each.keys for each in telling(down, held)] == told

    def test_alt_gr_types(self):
        assert telling({"Q"}, {"Ctrl", "Alt"}, alt_gr=True) == []


class FakeUser32:
    def __init__(self, swapped=False):
        self.down, self.swapped = set(), swapped

    def GetSystemMetrics(self, which):
        return int(self.swapped and which == 23)

    def GetAsyncKeyState(self, code):
        return -32768 if code in self.down else 0


class TestOnWindows:
    def watch(self, monkeypatch, **kwargs):
        user32 = FakeUser32(**kwargs)
        monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=user32), raising=False)
        return windows_watch.WindowsInputWatch(), user32

    def test_a_click_is_told_once(self, monkeypatch):
        watch, user32 = self.watch(monkeypatch)
        user32.down = {0x01}

        assert watch.poll() == [Clicked(Button.LEFT)]
        assert watch.poll() == []

        user32.down = set()
        watch.poll()
        user32.down = {0x01}
        assert watch.poll() == [Clicked(Button.LEFT)]

    def test_for_the_left_handed(self, monkeypatch):
        watch, user32 = self.watch(monkeypatch, swapped=True)
        user32.down = {0x02}

        assert watch.poll() == [Clicked(Button.LEFT)]

    def test_a_shortcut(self, monkeypatch):
        watch, user32 = self.watch(monkeypatch)
        user32.down = {0x11, 0x10, ord("S")}

        assert watch.poll() == [Pressed("Ctrl+Shift+S")]

    def test_typing_is_not_seen(self, monkeypatch):
        watch, user32 = self.watch(monkeypatch)
        user32.down = {ord("S"), 0x10}
        assert watch.poll() == []

        user32.down = {ord("Q"), 0x11, 0x12, 0xA5}
        assert watch.poll() == []

    def test_it_is_offered(self, monkeypatch):
        self.watch(monkeypatch)
        current = windows.WindowsPlatform()

        assert current.input_watch_unavailable_reason() == ""
        assert isinstance(current.watch_input(), inputwatch.InputWatch)


class FakeX11:
    """Key codes are the keysym names' own numbers here."""

    def __init__(self, opens=True):
        self.mask, self.down, self.opens, self.closed = 0, set(), opens, False
        self._codes = {}

    def XOpenDisplay(self, _name):
        return 7 if self.opens else None

    def XDefaultRootWindow(self, _display):
        return 1

    def XStringToKeysym(self, name):
        return self._codes.setdefault(name.decode(), 8 + len(self._codes))

    def XKeysymToKeycode(self, _display, keysym):
        return keysym

    def XQueryKeymap(self, _display, bits):
        raw = bytearray(32)
        for name in self.down:
            code = self._codes[name]
            raw[code // 8] |= 1 << code % 8
        bits.raw = bytes(raw)

    def XQueryPointer(self, _display, _root, *pointers):
        pointers[-1]._obj.value = self.mask

    def XCloseDisplay(self, _display):
        self.closed = True


class TestOnX11:
    @pytest.fixture
    def x11(self, monkeypatch):
        x11 = FakeX11()
        monkeypatch.setattr(x11_watch, "_load", lambda: x11)
        return x11

    def test_clicks_and_shortcuts(self, x11):
        watch = x11_watch.X11InputWatch()
        x11.mask = 1 << 10
        assert watch.poll() == [Clicked(Button.RIGHT)]

        x11.mask, x11.down = 0, {"Control_R", "c"}
        assert watch.poll() == [Pressed("Ctrl+C")]
        assert watch.poll() == []

        x11.down = {"c"}
        watch.poll()
        x11.down = {"c", "a"}
        assert watch.poll() == []

    def test_it_lets_go_of_the_server_once(self, x11):
        watch = x11_watch.X11InputWatch()
        watch.close()
        x11.closed = False
        watch.close()

        assert not x11.closed

    def test_wayland_has_none_and_says_why(self, monkeypatch):
        monkeypatch.setattr(linux.session, "on_x11", lambda: False)
        current = linux.LinuxPlatform()

        assert current.watch_input() is None
        assert "Wayland" in current.input_watch_unavailable_reason()

    def test_a_server_that_cannot_be_reached(self, monkeypatch):
        monkeypatch.setattr(linux.session, "on_x11", lambda: True)
        monkeypatch.setattr(x11_watch, "_load", lambda: FakeX11(opens=False))

        assert linux.LinuxPlatform().watch_input() is None
