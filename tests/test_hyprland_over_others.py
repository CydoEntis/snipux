"""Pinning a snip and seeing clicks on Hyprland, with the compositor faked."""

from __future__ import annotations

import socket

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QApplication, QWidget

from snipux.platform import linux, packages
from snipux.platform.base.inputwatch import Button, Clicked, Pressed
from snipux.platform.linux import over_others, session
from snipux.platform.linux.hyprland import cards, input_watch, pins


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def on_hyprland(monkeypatch):
    monkeypatch.setattr(session, "on_hyprland_wayland", lambda: True)
    monkeypatch.setattr(session, "on_x11", lambda: False)


class TestPinning:
    def test_it_is_offered(self, on_hyprland):
        current = linux.LinuxPlatform()

        assert current.can_pin()
        assert current.pin_unavailable_reason() == ""

    def test_hyprland_is_told_where_to_open_it_before_it_maps(self, monkeypatch, qapp):
        asked, mapped = [], []
        monkeypatch.setattr(pins, "evaluates", lambda code: asked.append(code) or True)
        monkeypatch.setattr(pins.QGuiApplication, "screenAt", lambda _at: FakeScreen())
        widget = QWidget(None, Qt.WindowType.Tool)

        assert pins.prepare(widget, QRect(100, 50, 300, 200), mapped.append)

        assert "move = { 100, 50 }" in asked[0]
        assert "size = { 300, 200 }" in asked[0]
        assert "pin = true" in asked[0]
        assert mapped == [widget.windowTitle()]
        assert widget.windowType() == Qt.WindowType.Window

    def test_a_hyprland_that_will_not_answer_leaves_the_window_alone(self, monkeypatch, qapp):
        monkeypatch.setattr(pins, "evaluates", lambda _code: False)
        monkeypatch.setattr(pins.QGuiApplication, "screenAt", lambda _at: FakeScreen())
        widget = QWidget(None, Qt.WindowType.Tool)

        assert not pins.prepare(widget, QRect(0, 0, 10, 10), lambda _title: None)
        assert widget.windowType() == Qt.WindowType.Tool


    def test_the_open_window_is_tagged_to_lose_its_title_bar(self, monkeypatch, qapp):
        asked = []
        monkeypatch.setattr(pins, "evaluates", lambda code: asked.append(code) or True)
        monkeypatch.setattr(
            pins.recording_windows, "find", lambda _size, title: "address:0x1"
        )

        pins.strip_title_bar(QWidget())

        assert "tag = '+pip'" in asked[0] and "address:0x1" in asked[0]


class TestTheResultCard:
    def test_it_is_offered(self, on_hyprland):
        assert linux.LinuxPlatform().shows_result_card()

    def test_a_wayland_that_cannot_place_it_keeps_the_notification(self, monkeypatch):
        monkeypatch.setattr(session, "on_hyprland_wayland", lambda: False)
        monkeypatch.setattr(session, "on_x11", lambda: False)

        assert not linux.LinuxPlatform().shows_result_card()

    def test_it_opens_where_asked_without_the_keyboard(self, monkeypatch, qapp):
        asked = []
        monkeypatch.setattr(cards, "evaluates", lambda code: asked.append(code) or True)
        monkeypatch.setattr(cards.QGuiApplication, "screenAt", lambda _at: FakeScreen())
        widget = QWidget(None, Qt.WindowType.Tool)

        assert cards.prepare(widget, QRect(1600, 1000, 300, 56), lambda _title: None)

        assert "move = { 1600, 1000 }" in asked[0]
        assert "no_initial_focus = true" in asked[0]
        assert widget.windowType() == Qt.WindowType.Window

    def test_a_hyprland_that_will_not_answer_shows_none(
        self, on_hyprland, monkeypatch, qapp
    ):
        monkeypatch.setattr(cards, "evaluates", lambda _code: False)
        widget = QWidget()

        assert not linux.LinuxPlatform().show_result_card(widget, QRect(0, 0, 10, 10))
        assert not widget.isVisible()


class FakeScreen:
    def name(self):
        return "DP-1"

    def geometry(self):
        return QRect(0, 0, 1920, 1080)


@pytest.fixture
def compositor(monkeypatch):
    """Hyprland's end of the event socket, and what it was asked to run."""
    ours, theirs = socket.socketpair()
    ours.setblocking(False)
    asked, windows = [], []
    monkeypatch.setattr(input_watch, "_connect", lambda: ours)
    monkeypatch.setattr(input_watch, "evaluates", lambda code: asked.append(code) or True)
    monkeypatch.setattr(input_watch, "own_clients", lambda: windows)
    monkeypatch.setattr(
        input_watch, "query", lambda _what: [{"activeWorkspace": {"id": 1}}]
    )
    yield theirs, asked, windows
    theirs.close()
    ours.close()


def window(title="Snipux", workspace=1):
    return {
        "initialTitle": title, "workspace": {"id": workspace},
        "at": [0, 0], "size": [500, 500],
    }


class TestSeeingInput:
    def test_clicks_and_shortcuts(self, compositor):
        events, _, _ = compositor
        watch = input_watch.HyprlandInputWatch()

        events.sendall(
            b"activewindow>>kitty,zsh\n"
            b"custom>>snipux-input,click,RIGHT,40,60\n"
            b"custom>>snipux-input,key,Ctrl+Shift+S,40,60\n"
        )

        assert watch.poll() == [Clicked(Button.RIGHT, at=(40, 60)), Pressed("Ctrl+Shift+S")]
        assert watch.poll() == []

    def test_a_line_arriving_in_two_pieces(self, compositor):
        events, _, _ = compositor
        watch = input_watch.HyprlandInputWatch()

        events.sendall(b"custom>>snipux-input,click,LE")
        assert watch.poll() == []
        events.sendall(b"FT,1,2\n")

        assert watch.poll() == [Clicked(Button.LEFT, at=(1, 2))]

    @pytest.mark.parametrize("shown, expected", [
        (window(), 0),
        (window(workspace=7), 1),
        (window(title="snipux-recording-frame-0-DP-1"), 1),
    ])
    def test_clicks_on_our_own_windows_are_left_out(self, compositor, shown, expected):
        events, _, windows = compositor
        windows.append(shown)
        watch = input_watch.HyprlandInputWatch()

        events.sendall(b"custom>>snipux-input,click,LEFT,40,60\n")

        assert len(watch.poll()) == expected

    def test_every_bind_passes_the_input_on_and_typing_is_never_bound(self, compositor):
        _, asked, _ = compositor
        input_watch.HyprlandInputWatch()

        assert "non_consuming = true" in asked[0]
        assert 'on("CTRL + S", "key,Ctrl+S", false)' in asked[0]
        assert 'on("S",' not in asked[0]
        assert 'on("SHIFT + S",' not in asked[0]

    def test_closing_takes_the_binds_away_once(self, compositor):
        _, asked, _ = compositor
        watch = input_watch.HyprlandInputWatch()

        watch.close()
        watch.close()

        assert len(asked) == 2 and "bind:remove()" in asked[1]

    def test_the_platform_offers_it(self, on_hyprland, compositor):
        current = linux.LinuxPlatform()

        assert current.input_watch_unavailable_reason() == ""
        assert isinstance(current.watch_input(), input_watch.HyprlandInputWatch)

    def test_the_pointer_is_where_hyprland_says(self, on_hyprland, monkeypatch):
        monkeypatch.setattr(over_others.ctl, "query", lambda _what: {"x": 12, "y": 34})

        assert linux.LinuxPlatform().pointer_position() == QPoint(12, 34)


class TestInstallingFfmpeg:
    @pytest.mark.parametrize("manager, command", [
        ("pacman", "sudo pacman -S ffmpeg"),
        ("apt", "sudo apt install ffmpeg"),
    ])
    def test_the_reason_ends_with_the_command(self, monkeypatch, manager, command):
        monkeypatch.setattr(packages, "_manager", manager)

        assert packages.with_ffmpeg_command("No ffmpeg.") == f"No ffmpeg. Install it with: {command}"

    def test_an_unknown_distribution_keeps_the_reason(self, monkeypatch):
        monkeypatch.setattr(packages, "_manager", None)

        assert packages.with_ffmpeg_command("No ffmpeg.") == "No ffmpeg."
