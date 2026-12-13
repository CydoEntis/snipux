"""The Linux platform on KDE Plasma's Wayland session: KWin asked to place a
pin or result card, the capture registry told what to do when KWin refuses,
and the session told apart. KWin is faked; no script reaches a real one."""

import os

import pytest
from PySide6.QtCore import QRect
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from snipux import log, setup_desktop
from snipux.platform import linux
from snipux.platform.linux import session
from snipux.platform.linux.kde import placing


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def kde_wayland(monkeypatch):
    monkeypatch.setattr(session, "on_kde_wayland", lambda: True)
    monkeypatch.setattr(session, "on_hyprland_wayland", lambda: False)


class TestTheScript:
    def test_it_places_this_processs_window_by_its_title_and_keeps_it_above(self):
        text = placing.script("snipux-kwin-3", QRect(100, -50, 300, 200))

        assert f"w.pid !== {os.getpid()}" in text
        assert 'w.caption !== "snipux-kwin-3"' in text
        assert "{x: 100, y: -50, width: 300, height: 200}" in text
        assert "w.keepAbove = true;" in text


class TestShowingPlaced:
    def test_found_at_once_is_asked_once(self):
        widget = QWidget()
        asked = []

        def run(body, answer):
            asked.append(body)
            return True

        placing.show_placed(widget, QRect(10, 20, 30, 40), run=run)

        assert len(asked) == 1
        assert widget.windowTitle().startswith("snipux-kwin-")
        assert widget.isVisible()
        widget.close()

    def test_a_window_not_yet_mapped_is_asked_for_again(self):
        widget = QWidget()
        answers = iter([False, False, True])
        asked = []

        def run(body, answer):
            asked.append(body)
            return next(answers)

        placing.show_placed(widget, QRect(10, 20, 30, 40), run=run)
        QTest.qWait(400)

        assert len(asked) == 3
        widget.close()

    def test_a_kwin_that_cannot_be_asked_is_said_once_and_not_retried(self, monkeypatch):
        notes = []
        monkeypatch.setattr(log, "note", lambda text, **_kw: notes.append(text))
        widget = QWidget()
        asked = []

        def run(body, answer):
            asked.append(body)
            raise placing.kwin_script.KWinScriptError("no KWin")

        placing.show_placed(widget, QRect(0, 0, 10, 10), run=run)
        QTest.qWait(150)

        assert len(asked) == 1 and len(notes) == 1
        widget.close()


class TestTheLinuxPlatformOnPlasma:
    def test_a_pin_and_the_result_card_are_offered(self, kde_wayland):
        current = linux.LinuxPlatform()

        assert current.can_pin()
        assert current.pin_unavailable_reason() == ""
        assert current.shows_result_card()

    def test_a_pin_is_placed_by_kwin(self, kde_wayland, monkeypatch):
        placed = []
        monkeypatch.setattr(placing, "show_placed", lambda widget, rect: placed.append(rect))

        linux.LinuxPlatform().show_pin(QWidget(), QRect(1, 2, 3, 4))

        assert placed == [QRect(1, 2, 3, 4)]

    def test_a_refused_screenshot_writes_kwins_entry(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")

        registry = linux.LinuxPlatform().build_capture_registry()

        kwin = next(iter(registry))
        assert kwin.name() == "kwin-screenshot"
        assert kwin._on_denied is setup_desktop.kde.screenshot_entry.grant

    def test_plasma_wayland_needs_qt_on_wayland_too(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")

        # The suite runs Qt offscreen: no shell around it, whatever the
        # login session says.
        assert session.on_kde_wayland() is False


class TestSettingsClashCheck:
    def test_it_asks_kdes_shortcut_service(self, monkeypatch):
        from snipux.platform.windows import HotkeyEventFilter
        from snipux.settings.pages.shortcuts import clashes

        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: False))
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: False)
        monkeypatch.setattr(setup_desktop, "is_kde_session", lambda: True)
        monkeypatch.setattr(
            setup_desktop, "find_kde_conflict",
            lambda shortcut: "Spectacle's “Capture Rectangular Region”",
        )

        checker = clashes.Checker({"snip": "Snip"})
        status = checker.status("snip", {"snip": "Control+Alt+S"}, "")

        assert checker.desktop == "KDE Plasma"
        assert status.kind == clashes.WARN
        assert "Spectacle" in status.text
