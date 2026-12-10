"""Omarchy's floating workspaces un-maximise a window when another one opens
beside it, the overlay included. `hyprctl` is faked throughout: what is tested
is what Snipux asks for, and when."""

import json
import os
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QSize, QSizeF
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QApplication, QWidget

from snipux import overlaychrome, platform, setup_desktop
from snipux.capture import Frame
from snipux.overlay import OverlayWindow
from snipux.platform import darwin, windows
from snipux.platform.linux.hyprland import keep_maximised, recording_windows
from snipux.platform.linux.hyprland.keep_maximised import MaximisedWindows, restore

from platform_fakes import FakeScreen, linux_platform

OVERLAY = "snipux-capture-overlay-HDMI_A_2"


@pytest.fixture(autouse=True)
def _app():
    return QApplication.instance() or QApplication([])


def _client(address, *, fullscreen=0, workspace=11, title="", pid=1):
    return {
        "address": address,
        "fullscreen": fullscreen,
        "workspace": {"id": workspace},
        "title": title,
        "pid": pid,
        "mapped": True,
    }


def _surface(title=OVERLAY):
    return SimpleNamespace(windowTitle=lambda: title)


def _overlay_client():
    return _client("0xccc", title=OVERLAY, pid=os.getpid())


@pytest.fixture
def rig(monkeypatch):
    """A Hyprland platform whose `hyprctl clients -j` answers with whatever
    `desk` holds at the time, whose dispatches are recorded, and whose watcher
    threads are queued instead of started."""
    impl = linux_platform(monkeypatch, session="wayland", qt_platform="wayland")
    monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
    desk, evals, handlers, threads = [], [], [], []

    def run(argv, **kwargs):
        if argv[:2] == ["hyprctl", "clients"]:
            return SimpleNamespace(returncode=0, stdout=json.dumps(desk), stderr="")
        # The handler left in Hyprland, apart from the dispatches made here.
        (handlers if "hl.on(" in argv[2] else evals).append(argv[2])
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(
        keep_maximised, "threading",
        SimpleNamespace(
            Thread=lambda target, args, **kwargs: SimpleNamespace(
                start=lambda: threads.append(lambda: target(*args))
            )
        ),
    )
    # The watcher's waits: no test should take real time over them.
    clock = [0.0]

    def monotonic():
        clock[0] += 0.1
        return clock[0]

    monkeypatch.setattr(
        keep_maximised, "time",
        SimpleNamespace(monotonic=monotonic, sleep=lambda seconds: None),
    )
    monkeypatch.setattr(MaximisedWindows, "_SETTLE_S", 0.0)
    return SimpleNamespace(
        impl=impl, kept=impl._maximised, desk=desk, evals=evals, handlers=handlers,
        threads=threads,
    )


class TestPuttingThemBack:
    def test_a_window_the_overlay_un_maximised_is_maximised_again(self, rig):
        rig.desk[:] = [_client("0xaaa", fullscreen=1), _client("0xbbb")]
        rig.impl.keep_others_maximised(_surface())
        assert len(rig.threads) == 1 and rig.evals == []

        # The overlay maps, and Omarchy drops the maximised window back to
        # its own size.
        rig.desk[:] = [_client("0xaaa"), _client("0xbbb"), _overlay_client()]
        rig.threads.pop()()

        assert len(rig.evals) == 1
        assert "mode = 'maximized'" in rig.evals[0] and "action = 'set'" in rig.evals[0]
        assert '"address:0xaaa"' in rig.evals[0]
        # And only that one: a window that was never maximised stays so.
        assert "0xbbb" not in rig.evals[0]

    def test_nothing_is_touched_until_the_overlay_has_mapped(self, rig):
        # Not maximised, and the overlay not there yet: maximising now would
        # only be undone when it arrives.
        rig.desk[:] = [_client("0xaaa")]
        assert restore({"0xaaa": 11}, {OVERLAY}) is False
        assert rig.evals == []

        rig.desk.append(_overlay_client())
        assert restore({"0xaaa": 11}, {OVERLAY}) is True
        assert len(rig.evals) == 1

    def test_another_programs_window_of_that_title_is_not_the_overlay(self, rig):
        rig.desk[:] = [
            _client("0xaaa"), _client("0xccc", title=OVERLAY, pid=os.getpid() + 1)
        ]

        assert restore({"0xaaa": 11}, {OVERLAY}) is False
        assert rig.evals == []

    def test_a_window_moved_or_closed_meanwhile_is_left_alone(self, rig):
        # Carried to another workspace since: no longer the overlay's doing.
        rig.desk[:] = [_client("0xaaa", workspace=4), _overlay_client()]

        assert restore({"0xaaa": 11, "0xgone": 11}, {OVERLAY}) is True
        assert rig.evals == []

    def test_hyprctl_failing_is_not_an_error(self, rig, monkeypatch):
        failing = Mock(side_effect=subprocess.TimeoutExpired("hyprctl", 2))
        monkeypatch.setattr(subprocess, "run", failing)

        rig.impl.keep_others_maximised(_surface())

        assert rig.threads == []
        assert restore({"0xaaa": 11}, {OVERLAY}) is False


class TestInsideHyprland:
    """Restored by a handler on `window.open`, before a frame is drawn: asked
    for from here afterwards, the window was seen to shrink and slide back
    under the result card."""

    def test_the_handler_is_in_place_before_the_surface_maps(self, rig):
        rig.desk[:] = [_client("0xaaa", fullscreen=1), _client("0xbbb")]

        rig.impl.keep_others_maximised(_surface())

        # Before any thread has run.
        (code,) = rig.handlers
        assert 'hl.on("window.open"' in code
        assert f'_G.snipux_maximised_before["{OVERLAY}"] = {{ ["0xaaa"] = 11 }}' in code
        assert "0xbbb" not in code

    def test_every_surface_of_a_snip_is_filed(self, rig):
        rig.desk[:] = [_client("0xaaa", fullscreen=1)]

        rig.impl.keep_others_maximised(_surface("snipux-capture-overlay-DP_1"))
        rig.impl.keep_others_maximised(_surface())

        assert [OVERLAY in code for code in rig.handlers] == [False, True]
        assert all('["0xaaa"] = 11' in code for code in rig.handlers)

    def test_nothing_is_left_there_when_nothing_is_maximised(self, rig):
        rig.desk[:] = [_client("0xaaa")]

        rig.impl.keep_others_maximised(_surface())

        assert rig.handlers == []


class TestWatching:
    def test_the_overlays_of_one_snip_share_one_watch(self, rig):
        rig.desk[:] = [_client("0xaaa", fullscreen=1)]
        titles = ["snipux-capture-overlay-DP_1", "snipux-capture-overlay-DP_2", OVERLAY]

        for title in titles:
            rig.impl.keep_others_maximised(_surface(title))

        assert len(rig.threads) == 1
        watch = rig.kept._watch
        assert watch.titles == set(titles)

        # Two of the three mapped is not yet all of them.
        rig.desk[:] = [_client("0xaaa")] + [
            _client(f"0x{n}", title=title, pid=os.getpid())
            for n, title in enumerate(titles[:2])
        ]
        assert restore(watch.before, watch.titles) is False
        assert rig.evals == []

    def test_the_list_read_beside_the_screenshot_is_used_once(self, rig):
        rig.desk[:] = [_client("0xaaa", fullscreen=1)]
        rig.impl.prefetch_snip_state([], SimpleNamespace())

        # By the time the overlay shows the window is already un-maximised
        # -- say a slow machine -- so asking again now would miss it.
        rig.desk[:] = [_client("0xaaa")]
        rig.impl.keep_others_maximised(_surface())

        assert rig.kept._watch.before == {"0xaaa": 11}
        # Used up: the next show reads the desk afresh.
        assert rig.kept._noted is None

    def test_a_list_read_long_ago_is_not_used(self, rig, monkeypatch):
        rig.desk[:] = [_client("0xaaa", fullscreen=1)]
        rig.kept.note()
        monkeypatch.setattr(MaximisedWindows, "_NOTED_TTL_S", 0.0)
        rig.desk[:] = [_client("0xbbb", fullscreen=1)]

        rig.impl.keep_others_maximised(_surface())

        assert rig.kept._watch.before == {"0xbbb": 11}

    def test_a_finished_watch_makes_way_for_the_next_show(self, rig):
        rig.desk[:] = [_client("0xaaa", fullscreen=1)]
        rig.impl.keep_others_maximised(_surface())
        rig.desk.append(_overlay_client())
        rig.threads.pop()()
        assert rig.kept._watch is None

        # A delayed snip hides the overlay and shows it again.
        rig.impl.keep_others_maximised(_surface())
        assert len(rig.threads) == 1

    def test_a_surface_that_never_maps_is_given_up_on(self, rig):
        rig.desk[:] = [_client("0xaaa", fullscreen=1)]
        rig.impl.keep_others_maximised(_surface())
        rig.threads.pop()()  # returns: the wait is bounded

        assert rig.evals == [] and rig.kept._watch is None

    def test_a_watch_that_fails_makes_way_too(self, rig, monkeypatch):
        rig.desk[:] = [_client("0xaaa", fullscreen=1)]
        rig.impl.keep_others_maximised(_surface())
        monkeypatch.setattr(
            keep_maximised, "restore", Mock(side_effect=RuntimeError("boom"))
        )

        rig.threads.pop()()

        assert rig.kept._watch is None

    def test_no_watch_is_started_when_nothing_is_maximised(self, rig):
        # True fullscreen (2) is not maximised, and Omarchy leaves it be.
        rig.desk[:] = [_client("0xaaa"), _client("0xbbb", fullscreen=2)]

        rig.impl.keep_others_maximised(_surface())

        assert rig.threads == [] and rig.kept._watch is None

    def test_nothing_is_asked_off_hyprland(self, rig, monkeypatch):
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: False)
        monkeypatch.setattr(
            subprocess, "run", Mock(side_effect=AssertionError("must not run"))
        )

        rig.impl.keep_others_maximised(_surface())

        assert rig.threads == []

    def test_other_platforms_do_nothing(self):
        assert windows.WindowsPlatform().keep_others_maximised(_surface()) is None
        assert darwin.DarwinPlatform().keep_others_maximised(_surface()) is None


class TestWhoAsks:
    @pytest.fixture
    def asked(self, monkeypatch):
        asked = []
        monkeypatch.setattr(platform.current, "keep_others_maximised", asked.append)
        return asked

    def test_every_show_of_the_overlay(self, asked):
        image = QImage(64, 64, QImage.Format.Format_RGB32)
        image.fill(0)
        frame = Frame(
            image=image, logical_origin=QPointF(0, 0), logical_size=QSizeF(64, 64)
        )
        window = OverlayWindow(frame, hints_enabled=False)
        try:
            window.show()
            window.hide()
            window.show()  # what a delayed snip does
        finally:
            window.close()

        assert asked == [window, window]

    def test_the_delay_countdown(self, asked):
        countdown = overlaychrome.DelayCountdown()
        try:
            countdown.show_centered_on(QRect(0, 0, 800, 600))
        finally:
            countdown.close()

        # Named, because the windows are found again by title.
        assert [widget.windowTitle() for widget in asked] == ["snipux-countdown"]

    def test_each_surface_of_a_recording(self, rig, monkeypatch):
        screen = FakeScreen(QRect(0, 0, 1920, 1080), name="DP-1")
        monkeypatch.setattr(QGuiApplication, "screenAt", staticmethod(lambda at: screen))
        bar, edge, titles = QWidget(), QWidget(), []

        recording_windows.place_controls(bar, QPoint(5, 5), QSize(80, 20), titles.append)
        recording_windows.show_frame([edge], titles.append)
        edge.close()

        assert titles == [bar.windowTitle(), edge.windowTitle()]


class TestRecents:
    def test_putting_them_up_keeps_what_is_under_them_maximised(self, monkeypatch):
        from snipux.history import showing

        asked = []
        monkeypatch.setattr(showing, "detect_session_type", lambda: "wayland")
        monkeypatch.setattr(platform.current, "keep_others_maximised", asked.append)
        widget = QWidget()

        showing.show_over(widget, QGuiApplication.primaryScreen())
        widget.close()

        assert asked == [widget]
