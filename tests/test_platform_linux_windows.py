"""Where Linux lets Snipux put its windows, and how they get there."""

import json
import os
import shutil
import subprocess
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QMargins, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication

from snipux import capture, setup_desktop
from snipux.platform import darwin, linux, windows
from snipux.platform.linux.hyprland import overlay_focus, own_windows
from snipux.platform.linux.hyprland.overlay_focus import KeyboardRetake, OverlayFocus
from snipux.platform.linux.hyprland.overlay_rules import overlay_rule_code

from platform_fakes import FakeScreen, linux_platform


@pytest.fixture(autouse=True)
def _windows_leaves_it_to_qt(monkeypatch):
    """These screens are not among the ones Windows has."""
    monkeypatch.setattr(windows.work_area, "taken_by_the_taskbar", lambda screen: None)


class TestReservedTop:
    """How much of a monitor's top edge the desktop's own chrome owns.

    Chrome placement only -- the capture is untouched by this. Zero is the
    safe answer everywhere, which is what every platform without an
    override returns.
    """

    _linux = staticmethod(linux_platform)

    def test_the_portable_answer_is_the_gap_qt_already_reports(self):
        # Windows and macOS inherit this: Qt is told the truth there.
        screen = FakeScreen(QRect(0, 0, 1920, 1080), QRect(0, 40, 1920, 1040))

        assert windows.WindowsPlatform().reserved_top(screen) == 40
        assert darwin.DarwinPlatform().reserved_top(screen) == 40

    def test_no_gap_reported_is_no_inset(self):
        screen = FakeScreen(QRect(0, 0, 1920, 1080))

        assert windows.WindowsPlatform().reserved_top(screen) == 0

    def test_x11_falls_back_to_the_work_area_qt_did_not_pass_on(self, monkeypatch):
        # The measured case: GNOME reserves 32px and Qt reports none of it.
        platform_impl = self._linux(
            monkeypatch, xprop="_NET_WORKAREA(CARDINAL) = 0, 32, 6400, 1337\n"
        )
        screen = FakeScreen(QRect(1920, 0, 2560, 1440))

        assert platform_impl.reserved_top(screen) == 32

    def test_a_monitor_mounted_below_the_desktops_top_edge_is_already_clear(self, monkeypatch):
        # The work area is one rect for the whole virtual desktop, so a
        # monitor hung lower than its top is past the bar by definition.
        platform_impl = self._linux(
            monkeypatch, xprop="_NET_WORKAREA(CARDINAL) = 0, 32, 6400, 1337\n"
        )

        assert platform_impl.reserved_top(FakeScreen(QRect(0, 201, 1920, 1080))) == 0

    def test_qt_having_an_answer_already_wins_without_shelling_out(self, monkeypatch):
        def fail(*a, **k):
            raise AssertionError("xprop must not run when Qt already knows")

        monkeypatch.setattr(subprocess, "run", fail)
        platform_impl = self._linux(monkeypatch)

        screen = FakeScreen(QRect(0, 0, 1920, 1080), QRect(0, 27, 1920, 1053))
        assert platform_impl.reserved_top(screen) == 27

    def test_wayland_asks_nothing_and_reserves_nothing(self, monkeypatch):
        # `show_on_screen` fullscreens the overlay onto one output there,
        # and GNOME hides its top bar for a fullscreen window -- watched
        # happen on a real GNOME Wayland session for SNX-110.
        def fail(*a, **k):
            raise AssertionError("there is no _NET_WORKAREA on Wayland")

        monkeypatch.setattr(subprocess, "run", fail)
        platform_impl = self._linux(monkeypatch, session="wayland")

        assert platform_impl.reserved_top(FakeScreen(QRect(0, 0, 1920, 1080))) == 0

    def test_wayland_reads_a_real_reservation_rather_than_assuming_none(self, monkeypatch):
        # SNX-110 AC: "if GNOME does reserve space on Wayland, it is read
        # rather than assumed away." There is no `_NET_WORKAREA` to shell
        # out for on Wayland, but Qt's own `availableGeometry()` is still
        # asked (the `portable` line runs unconditionally) -- so a
        # compositor that did carve out top-edge space would already show
        # up here, not get flattened to 0.
        def fail(*a, **k):
            raise AssertionError("there is no _NET_WORKAREA on Wayland")

        monkeypatch.setattr(subprocess, "run", fail)
        platform_impl = self._linux(monkeypatch, session="wayland")
        screen = FakeScreen(QRect(0, 0, 1920, 1080), QRect(0, 32, 1920, 1048))

        assert platform_impl.reserved_top(screen) == 32

    def test_hyprland_wayland_reads_each_outputs_reserved_edges(self, monkeypatch):
        platform_impl = self._linux(
            monkeypatch, session="wayland", qt_platform="wayland"
        )
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        calls = []
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda argv, **kwargs: calls.append(argv)
            or SimpleNamespace(
                returncode=0,
                stdout=(
                    '[{"name":"DP-2","reserved":[0,26,0,0]},'
                    '{"name":"HDMI-A-2","reserved":[0,30,0,4]}]'
                ),
            ),
        )

        left = FakeScreen(QRect(0, 180, 1920, 1080), name="DP-2")
        middle = FakeScreen(QRect(1920, 0, 2560, 1440), name="HDMI-A-2")

        assert platform_impl.reserved_margins(left) == QMargins(0, 26, 0, 0)
        assert platform_impl.reserved_margins(middle) == QMargins(0, 30, 0, 4)
        assert calls == [["hyprctl", "monitors", "-j"]]

    def _hyprctl(self, monkeypatch, answers):
        """Make `hyprctl monitors -j` answer each of `answers` in turn."""
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            return SimpleNamespace(returncode=0, stdout=answers[min(len(calls), len(answers)) - 1])

        monkeypatch.setattr(subprocess, "run", run)
        return calls

    def test_hyprland_asks_again_once_its_answer_is_old(self, monkeypatch):
        # Omarchy starts snipux at login beside Waybar. Asked before Waybar
        # had reserved its strip, the first answer is "nothing", and it must
        # not be kept for the rest of the session.
        platform_impl = self._linux(monkeypatch, session="wayland", qt_platform="wayland")
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        calls = self._hyprctl(monkeypatch, [
            '[{"name":"eDP-1","x":0,"y":0,"reserved":[0,0,0,0]}]',
            '[{"name":"eDP-1","x":0,"y":0,"reserved":[0,26,0,0]}]',
        ])
        clock = [100.0]
        monkeypatch.setattr(time, "monotonic", lambda: clock[0])
        screen = FakeScreen(QRect(0, 0, 1920, 1080), name="eDP-1")

        assert platform_impl.reserved_top(screen) == 0
        assert platform_impl.reserved_top(screen) == 0     # same snip: not asked again
        clock[0] += 10
        assert platform_impl.reserved_top(screen) == 26

        assert len(calls) == 2

    def test_hyprland_matches_by_position_when_qt_has_no_output_name(self, monkeypatch):
        platform_impl = self._linux(monkeypatch, session="wayland", qt_platform="wayland")
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        self._hyprctl(monkeypatch, [
            '[{"name":"DP-1","x":0,"y":0,"reserved":[0,30,0,0]},'
            '{"name":"DP-2","x":1920,"y":0,"reserved":[0,26,0,0]}]',
        ])

        screen = FakeScreen(QRect(1920, 0, 2560, 1440), name="")

        assert platform_impl.reserved_top(screen) == 26

    def test_an_offscreen_qt_platform_asks_nothing(self, monkeypatch):
        # The headless suite runs inside a real X11 login session, so
        # `XDG_SESSION_TYPE` says x11 while nothing is painting over
        # anything. Without this the result would depend on whether the
        # developer running the suite has a GNOME bar.
        def fail(*a, **k):
            raise AssertionError("no shell to hide behind under offscreen")

        monkeypatch.setattr(subprocess, "run", fail)
        platform_impl = self._linux(monkeypatch, qt_platform="offscreen")

        assert platform_impl.reserved_top(FakeScreen(QRect(0, 0, 1920, 1080))) == 0

    @pytest.mark.parametrize(
        "stdout", ["", "_NET_WORKAREA(CARDINAL) = \n", "nonsense", "_NET_WORKAREA = a, b, c, d\n"]
    )
    def test_an_unreadable_answer_reserves_nothing(self, monkeypatch, stdout):
        platform_impl = self._linux(monkeypatch, xprop=stdout)

        assert platform_impl.reserved_top(FakeScreen(QRect(0, 0, 1920, 1080))) == 0

    def test_a_missing_xprop_reserves_nothing(self, monkeypatch):
        # Same "degrade, never raise" rule the wmctrl-backed window
        # provider already follows.
        def missing(*a, **k):
            raise FileNotFoundError("xprop")

        monkeypatch.setattr(subprocess, "run", missing)
        platform_impl = self._linux(monkeypatch)

        assert platform_impl.reserved_top(FakeScreen(QRect(0, 0, 1920, 1080))) == 0


class TestReservedMargins:
    """Every edge, not only the top: a dock or taskbar can sit on any of
    them, and a bar clamped against an edge the shell paints over cannot be
    clicked.
    """

    MEASURED_WORKAREA = "_NET_WORKAREA(CARDINAL) = 0, 32, 6400, 1337\n"

    _linux = staticmethod(linux_platform)

    def test_the_portable_answer_reads_a_taskbar_on_any_edge(self):
        # Windows and macOS inherit this: Qt is told the truth there.
        screen = FakeScreen(QRect(0, 0, 1920, 1080), QRect(48, 0, 1872, 1040))

        assert windows.WindowsPlatform().reserved_margins(screen) == QMargins(48, 0, 0, 40)

    def test_x11_reads_a_bottom_dock_on_the_monitor_it_sits_on(self, monkeypatch):
        # The reporting desk: the dock is fixed to the bottom of the tall
        # middle monitor, and both shorter monitors end above where it
        # starts, so neither of them is inset at all.
        platform_impl = self._linux(monkeypatch, xprop=self.MEASURED_WORKAREA)

        middle = FakeScreen(QRect(1920, 0, 2560, 1440))
        left = FakeScreen(QRect(0, 201, 1920, 1080))
        right = FakeScreen(QRect(4480, 188, 1920, 1080))
        assert platform_impl.reserved_margins(middle) == QMargins(0, 32, 0, 71)
        assert platform_impl.reserved_margins(left) == QMargins()
        assert platform_impl.reserved_margins(right) == QMargins()

    def test_x11_reads_a_left_dock_on_the_monitor_against_that_edge(self, monkeypatch):
        # Ubuntu's own default puts the dock down the left edge.
        platform_impl = self._linux(
            monkeypatch, xprop="_NET_WORKAREA(CARDINAL) = 64, 32, 6336, 1408\n"
        )

        left = FakeScreen(QRect(0, 201, 1920, 1080))
        middle = FakeScreen(QRect(1920, 0, 2560, 1440))
        assert platform_impl.reserved_margins(left) == QMargins(64, 0, 0, 0)
        assert platform_impl.reserved_margins(middle) == QMargins(0, 32, 0, 0)


class TestSkipMapAnimation:
    """Whether the overlay can be mapped without the compositor's opening
    animation. The reveal wait it needs otherwise was nearly half of the time
    a snip took to appear.
    """

    _linux = staticmethod(linux_platform)

    @pytest.fixture(autouse=True)
    def _qapp(self):
        from PySide6.QtWidgets import QApplication

        return QApplication.instance() or QApplication([])

    @staticmethod
    def _widget():
        from PySide6.QtWidgets import QWidget

        return QWidget()

    def test_macos_does_not_claim_it(self):
        # Windows claims it through DWM -- see
        # TestWindowsSkipsTheOverlaysOpeningAnimation.
        widget = self._widget()

        assert darwin.DarwinPlatform().skip_map_animation(widget) is False
        assert not widget.testAttribute(Qt.WidgetAttribute.WA_X11NetWmWindowTypeSplash)

    def test_x11_marks_the_window_a_splash_screen(self, monkeypatch):
        platform_impl = self._linux(monkeypatch)
        widget = self._widget()

        assert platform_impl.skip_map_animation(widget) is True
        assert widget.testAttribute(Qt.WidgetAttribute.WA_X11NetWmWindowTypeSplash)

    @pytest.mark.parametrize("session,qt_platform", [("wayland", "wayland"), ("x11", "offscreen")])
    def test_anywhere_else_on_linux_the_reveal_stays(self, monkeypatch, session, qt_platform):
        platform_impl = self._linux(monkeypatch, session=session, qt_platform=qt_platform)
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: False)
        widget = self._widget()

        assert platform_impl.skip_map_animation(widget) is False
        assert not widget.testAttribute(Qt.WidgetAttribute.WA_X11NetWmWindowTypeSplash)

    def test_hyprland_installs_an_exact_runtime_overlay_rule(self, monkeypatch):
        platform_impl = self._linux(
            monkeypatch, session="wayland", qt_platform="wayland"
        )
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        calls = []
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda argv, **kwargs: calls.append((argv, kwargs))
            or SimpleNamespace(returncode=0),
        )
        widget = self._widget()

        assert platform_impl.skip_map_animation(widget) is True
        assert widget.windowTitle() == "snipux-capture-overlay"
        assert calls[0][0][:2] == ["hyprctl", "eval"]
        assert "_G.snipux_capture_overlay_rule" in calls[0][0][2]
        assert " or hl.window_rule" in calls[0][0][2]
        assert "title = '^snipux-capture-overlay$'" in calls[0][0][2]
        assert "no_anim = true" in calls[0][0][2]

        # One resident process installs one rule, not one duplicate per snip.
        assert platform_impl.skip_map_animation(self._widget()) is True
        assert len(calls) == 1

    def test_hyprland_keeps_the_opacity_fallback_when_the_rule_fails(
        self, monkeypatch
    ):
        platform_impl = self._linux(
            monkeypatch, session="wayland", qt_platform="wayland"
        )
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(returncode=1),
        )

        assert platform_impl.skip_map_animation(self._widget()) is False

    def test_hyprland_places_an_overlay_with_an_output_specific_static_rule(
        self, monkeypatch
    ):
        platform_impl = self._linux(
            monkeypatch, session="wayland", qt_platform="wayland"
        )
        platform_impl._overlays.ready = True
        calls = []
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda argv, **kwargs: calls.append((argv, kwargs))
            or SimpleNamespace(returncode=0),
        )
        widget = self._widget()
        screen = SimpleNamespace(name=lambda: "HDMI-A-2")

        assert platform_impl.place_capture_overlay(widget, screen) is True
        assert widget.windowTitle() == "snipux-capture-overlay-HDMI_A_2"
        code = calls[0][0][2]
        assert "_G.snipux_capture_overlay_rule_v4_HDMI_A_2" in code
        assert "decorate = false" in code
        assert "monitor = \"HDMI-A-2 silent\"" in code
        assert "float = true" in code
        assert "move = { 0, 0 }" in code
        assert "size = { 'monitor_w', 'monitor_h' }" in code

    def test_hyprland_pins_every_overlay_so_nothing_can_tile_it(self):
        # Reported on Omarchy with three monitors: snipping with the pointer
        # on a workspace in floating mode squeezed the windows on the other
        # monitors into half their width until the snip ended. Hyprland
        # first matches a new window on the focused workspace, Omarchy's
        # floating-workspace script claims it there, and then tiles it when
        # it lands on the tiling workspace this rule sends it to. A pinned
        # window is the one thing that script (and Hyprland) never tiles.
        for output in ("DP-2", "HDMI-A-2", "DP-1"):
            code = overlay_rule_code(output)

            assert "float = true" in code
            assert "pin = true" in code
            assert f'monitor = "{output} silent"' in code

    def test_hyprland_retires_the_overlay_rules_older_builds_left(
        self, monkeypatch
    ):
        platform_impl = self._linux(
            monkeypatch, session="wayland", qt_platform="wayland"
        )
        platform_impl._overlays.ready = True
        calls = []
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda argv, **kwargs: calls.append(argv) or SimpleNamespace(returncode=0),
        )

        assert (
            platform_impl.place_capture_overlay(
                self._widget(), SimpleNamespace(name=lambda: "DP-1")
            )
            is True
        )

        retire, rule = calls[0][2].split("\n")[:2]
        # Before the rule is built, so an older one for the same title --
        # unpinned -- is not still matching beside it.
        assert "set_enabled(false)" in retire
        assert "_G[k] = nil" in retire
        # Every per-output rule but this build's own. The trailing
        # underscore is what spares `skip_map_animation`'s rule.
        assert "k:find('^snipux_capture_overlay_rule_')" in retire
        assert "not k:find('^snipux_capture_overlay_rule_v4_')" in retire
        # A name of its own: Hyprland keys rules by name, and the older
        # build's is the one just switched off.
        assert 'name = "snipux-capture-overlay-v4-DP-1"' in rule
        assert "enabled = true" in rule

    def test_hyprland_installs_every_screens_rule_in_one_call_per_snip(
        self, monkeypatch
    ):
        platform_impl = self._linux(
            monkeypatch, session="wayland", qt_platform="wayland"
        )
        platform_impl._overlays.ready = True
        screens = [SimpleNamespace(name=lambda n=n: n) for n in ("HDMI-A-2", "DP-2", "DP-1")]
        monkeypatch.setattr(QGuiApplication, "screens", lambda: screens)
        clock = [50.0]
        monkeypatch.setattr(time, "monotonic", lambda: clock[0])
        calls = []
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda argv, **kwargs: calls.append(argv) or SimpleNamespace(returncode=0),
        )

        widgets = [self._widget() for _ in screens]
        for widget, screen in zip(widgets, screens):
            assert platform_impl.place_capture_overlay(widget, screen) is True

        # Three overlays, one `hyprctl eval`, a rule for each output...
        assert len(calls) == 1
        for name in ("HDMI_A_2", "DP_2", "DP_1"):
            assert f"_G.snipux_capture_overlay_rule_v4_{name}" in calls[0][2]
        # ...and every window still carries its own output's title.
        assert [w.windowTitle() for w in widgets] == [
            "snipux-capture-overlay-HDMI_A_2",
            "snipux-capture-overlay-DP_2",
            "snipux-capture-overlay-DP_1",
        ]

        # A later snip re-sends them: a Hyprland reload in between drops the
        # rules, and a stale cache would bring the fullscreen flash back.
        clock[0] += 30.0
        assert platform_impl.place_capture_overlay(self._widget(), screens[0]) is True
        assert len(calls) == 2

    def _focus_rig(self, monkeypatch, replies):
        """A Hyprland platform whose timers are queued, not waited for, and
        whose `hyprctl` answers come from `replies` in order."""
        platform_impl = self._linux(
            monkeypatch, session="wayland", qt_platform="wayland"
        )
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        timers = []
        monkeypatch.setattr(
            QTimer, "singleShot", staticmethod(lambda ms, fn: timers.append(fn))
        )
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            return SimpleNamespace(returncode=0, stdout=replies.pop(0), stderr="")

        monkeypatch.setattr(subprocess, "run", run)
        # Qt's own word on whether a key focus arrived; the offscreen
        # platform has no compositor to hand one out.
        monkeypatch.setattr(overlay_focus, "has_keyboard", lambda: True)
        return platform_impl, timers, calls

    def _overlay_widget(self, title):
        widget = self._widget()
        widget.setWindowTitle(title)
        widget.show()
        return widget

    def test_hyprland_focuses_only_the_last_overlay_shown(self, monkeypatch):
        platform_impl, timers, calls = self._focus_rig(monkeypatch, ["ok"])
        others = [
            self._overlay_widget("snipux-capture-overlay-DP_1"),
            self._overlay_widget("snipux-capture-overlay-DP_2"),
        ]
        active = self._overlay_widget("snipux-capture-overlay-HDMI_A_2")

        # Every overlay asks as it is shown; the one on the pointer's
        # monitor is shown last and is the one that must end up focused.
        for widget in (*others, active):
            assert platform_impl.take_keyboard_focus(widget) is True
        assert len(timers) == 1 and calls == []
        timers.pop()()

        assert len(calls) == 1
        code = calls[0][2]
        assert calls[0][:2] == ["hyprctl", "eval"]
        assert "hl.dsp.focus" in code
        # The title is a regex for Hyprland, so its hyphens arrive escaped.
        assert "HDMI_A_2$" in code and "DP_1" not in code and "DP_2" not in code

    def test_hyprland_keeps_asking_until_the_overlay_is_mapped(self, monkeypatch):
        platform_impl, timers, calls = self._focus_rig(
            monkeypatch,
            ["warning: hl.focus: window not found", "warning: hl.focus: window not found", "ok"],
        )
        platform_impl.take_keyboard_focus(self._overlay_widget("snipux-capture-overlay-DP_1"))

        timers.pop()()  # first try: Qt has not committed a frame yet
        assert len(timers) == 1
        timers.pop()()
        assert len(timers) == 1
        timers.pop()()  # mapped: focused, so no further retry
        timers.pop()()  # and the keyboard arrived: nothing more to ask

        assert len(calls) == 3 and timers == []

    def test_hyprland_asks_again_once_another_programs_menu_lets_go(self, monkeypatch):
        platform_impl, timers, calls = self._focus_rig(monkeypatch, ["ok"] * 4)
        has_keyboard = [False]
        monkeypatch.setattr(overlay_focus, "has_keyboard", lambda: has_keyboard[0])
        platform_impl.take_keyboard_focus(self._overlay_widget("snipux-capture-overlay-DP_1"))
        timers.pop()()  # Hyprland says "ok" -- and the open menu keeps the keys

        # No key focus has reached Qt, so it is asked for again, and again.
        timers.pop()()
        timers.pop()()
        assert len(calls) == 3 and len(timers) == 1
        assert all("hl.dsp.focus" in argv[2] and "DP_1$" in argv[2] for argv in calls)

        # The menu closes; this ask is the one that lands.
        has_keyboard[0] = True
        timers.pop()()

        # Then it stops, so a window the user turns to keeps the keyboard.
        assert len(calls) == 3 and timers == []

    def test_hyprland_stops_asking_when_the_overlay_closes(self, monkeypatch):
        platform_impl, timers, calls = self._focus_rig(monkeypatch, ["ok"] * 4)
        monkeypatch.setattr(overlay_focus, "has_keyboard", lambda: False)
        widget = self._overlay_widget("snipux-capture-overlay-DP_1")
        platform_impl.take_keyboard_focus(widget)
        timers.pop()()
        timers.pop()()
        assert len(calls) == 2

        widget.hide()
        timers.pop()()

        assert len(calls) == 2 and timers == []

    def test_hyprland_does_not_ask_for_the_keyboard_for_ever(self, monkeypatch):
        platform_impl, timers, calls = self._focus_rig(monkeypatch, ["ok"] * 1000)
        monkeypatch.setattr(overlay_focus, "has_keyboard", lambda: False)
        platform_impl.take_keyboard_focus(self._overlay_widget("snipux-capture-overlay-DP_1"))

        while timers:
            timers.pop()()

        assert len(calls) == 1 + KeyboardRetake.MAX_TRIES

    def test_a_second_snip_starts_its_own_asking(self, monkeypatch):
        platform_impl, timers, calls = self._focus_rig(monkeypatch, ["ok"] * 4)
        first = self._overlay_widget("snipux-capture-overlay-DP_1")
        platform_impl.take_keyboard_focus(first)
        while timers:
            timers.pop()()
        first.hide()

        monkeypatch.setattr(overlay_focus, "has_keyboard", lambda: False)
        platform_impl.take_keyboard_focus(self._overlay_widget("snipux-capture-overlay-DP_2"))
        timers.pop()()
        timers.pop()()

        assert "DP_2$" in calls[-1][2] and len(calls) == 3

    def test_hyprland_gives_up_asking_for_a_window_that_never_maps(self, monkeypatch):
        replies = ["warning: hl.focus: window not found"] * 40
        platform_impl, timers, calls = self._focus_rig(monkeypatch, replies)
        platform_impl.take_keyboard_focus(self._overlay_widget("snipux-capture-overlay-DP_1"))

        while timers:
            timers.pop()()

        assert len(calls) == OverlayFocus.MAX_TRIES

    def test_keyboard_focus_is_left_alone_off_hyprland(self, monkeypatch):
        platform_impl = self._linux(monkeypatch, session="wayland", qt_platform="wayland")
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: False)
        monkeypatch.setattr(
            subprocess, "run", Mock(side_effect=AssertionError("must not run"))
        )

        assert platform_impl.take_keyboard_focus(
            self._overlay_widget("snipux-capture-overlay-DP_1")
        ) is True

    def test_prefetch_answers_the_overlays_questions_before_the_screenshot(
        self, monkeypatch
    ):
        platform_impl = self._linux(
            monkeypatch, session="wayland", qt_platform="wayland"
        )
        platform_impl._overlays.ready = True
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            return SimpleNamespace(
                returncode=0,
                stdout='[{"name":"DP-1","focused":true}]' if argv[1] == "monitors" else "ok",
                stderr="",
            )

        monkeypatch.setattr(subprocess, "run", run)
        asked = []
        provider = SimpleNamespace(active_window=lambda: asked.append(1))

        platform_impl.prefetch_snip_state(["DP-1", "DP-2"], provider)

        assert [c[1] for c in calls] == ["monitors", "eval", "clients"]
        assert asked == [1]
        calls.pop()  # the maximised windows: test_platform_linux_maximised.py

        # What the overlay then asks for is already there: no more spawns.
        monkeypatch.setattr(QGuiApplication, "screens", lambda: [
            SimpleNamespace(name=lambda: "DP-1", geometry=lambda: QRect(0, 0, 10, 10)),
            SimpleNamespace(name=lambda: "DP-2"),
        ])
        assert platform_impl.active_screen_geometry() == QRect(0, 0, 10, 10)
        assert platform_impl.place_capture_overlay(
            self._widget(), SimpleNamespace(name=lambda: "DP-2")
        ) is True
        assert len(calls) == 2

    def test_prefetch_does_nothing_off_hyprland_and_never_raises(self, monkeypatch):
        platform_impl = self._linux(monkeypatch, session="wayland", qt_platform="wayland")
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: False)
        monkeypatch.setattr(
            subprocess, "run", Mock(side_effect=AssertionError("must not run"))
        )
        platform_impl.prefetch_snip_state(["DP-1"], SimpleNamespace())

        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        monkeypatch.setattr(subprocess, "run", Mock(side_effect=RuntimeError("boom")))
        platform_impl.prefetch_snip_state(["DP-1"], SimpleNamespace())  # swallowed

    def test_capture_overlay_placement_leaves_fullscreen_as_the_fallback(
        self, monkeypatch
    ):
        platform_impl = self._linux(
            monkeypatch, session="wayland", qt_platform="wayland"
        )
        platform_impl._overlays.ready = True
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(returncode=1),
        )
        widget = self._widget()

        assert (
            platform_impl.place_capture_overlay(
                widget, SimpleNamespace(name=lambda: "DP-1")
            )
            is False
        )
        assert widget.windowTitle() == ""


class TestHyprlandTreatsSnipuxWindowsAsItsOwn:
    """Settings, the editors and the history panel are frameless and draw
    their own title bar. On an Omarchy floating workspace each also got the
    compositor's, and Snipux's own maximise button did nothing."""

    @pytest.fixture(autouse=True)
    def _qapp(self):
        from PySide6.QtWidgets import QApplication

        return QApplication.instance() or QApplication([])

    def _hyprland(self, monkeypatch, clients=None):
        monkeypatch.setattr(capture, "detect_session_type", lambda: "wayland")
        monkeypatch.setattr(
            QGuiApplication, "platformName", staticmethod(lambda: "wayland")
        )
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        calls = []
        state = {"clients": clients or []}

        def run(argv, **kwargs):
            calls.append(argv)
            if argv[:2] == ["hyprctl", "clients"]:
                return SimpleNamespace(returncode=0, stdout=json.dumps(state["clients"]))
            return SimpleNamespace(returncode=0, stdout="ok")

        monkeypatch.setattr(subprocess, "run", run)
        return linux.LinuxPlatform(), calls, state

    @staticmethod
    def _window(title="shot.png", size=(640, 480)):
        from PySide6.QtWidgets import QWidget

        widget = QWidget()
        widget.setWindowTitle(title)
        widget.resize(*size)
        return widget

    def _client(self, widget, address="0xabc", **extra):
        return {
            "pid": os.getpid(),
            "address": address,
            "title": widget.windowTitle(),
            "size": [widget.width(), widget.height()],
            "fullscreen": 0,
            **extra,
        }

    def test_the_process_is_named_after_its_desktop_entry(self, monkeypatch):
        named = []
        monkeypatch.setattr(
            QGuiApplication, "setDesktopFileName", staticmethod(named.append)
        )

        linux.LinuxPlatform().set_app_identity()

        assert named == ["snipux"]

    def test_a_window_is_shown_without_a_second_title_bar(self, monkeypatch):
        platform_impl, calls, _ = self._hyprland(monkeypatch)

        platform_impl.prepare_window(self._window())
        platform_impl.prepare_window(self._window())

        # Every time, by name: a Hyprland reload drops runtime rules.
        assert len(calls) == 2
        assert calls[0][:2] == ["hyprctl", "eval"]
        assert "name = 'snipux-own-chrome'" in calls[0][2]
        assert "class = '^snipux$'" in calls[0][2]
        assert "decorate = false" in calls[0][2]

    def test_nothing_is_asked_of_hyprland_anywhere_else(self, monkeypatch):
        platform_impl, calls, _ = self._hyprland(monkeypatch)
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: False)
        widget = self._window()

        platform_impl.prepare_window(widget)

        assert platform_impl.toggle_maximised(widget) is False
        assert platform_impl.minimise(widget) is False
        assert platform_impl.maximised(widget) is None
        assert calls == []

    def test_maximise_goes_through_hyprlands_dispatcher(self, monkeypatch):
        widget = self._window()
        platform_impl, calls, state = self._hyprland(monkeypatch)
        state["clients"] = [
            {"pid": 1, "address": "0x1", "title": widget.windowTitle(),
             "size": [640, 480]},
            self._client(widget),
        ]
        # Hyprland calls every window maximised; only a real toggle counts.
        assert platform_impl.maximised(widget) is False

        original = subprocess.run

        def run(argv, **kwargs):
            if argv[:2] == ["hyprctl", "eval"]:
                # The window grows before the widget hears about it.
                state["clients"] = [
                    self._client(widget, fullscreen=1) | {"size": [1920, 1050]}
                ]
            return original(argv, **kwargs)

        monkeypatch.setattr(subprocess, "run", run)

        assert platform_impl.toggle_maximised(widget) is True

        dispatched = [argv[2] for argv in calls if argv[:2] == ["hyprctl", "eval"]]
        assert len(dispatched) == 1
        assert "mode = 'maximized'" in dispatched[0]
        assert "window = 'address:0xabc'" in dispatched[0]
        assert platform_impl.maximised(widget) is True

    def test_the_window_focused_last_wins_between_two_alike(self, monkeypatch):
        widget = self._window()
        platform_impl, _, state = self._hyprland(monkeypatch)
        state["clients"] = [
            self._client(widget, address="0xold", focusHistoryID=3),
            self._client(widget, address="0xnew", focusHistoryID=0),
        ]

        assert own_windows.address_of(widget) == "0xnew"

    def test_a_window_hyprland_does_not_know_is_left_to_qt(self, monkeypatch):
        platform_impl, calls, _ = self._hyprland(monkeypatch)

        assert platform_impl.toggle_maximised(self._window()) is False
        assert not [argv for argv in calls if argv[:2] == ["hyprctl", "eval"]]

    def test_minimise_uses_omarchys_when_it_is_there(self, monkeypatch):
        widget = self._window()
        platform_impl, calls, state = self._hyprland(monkeypatch)
        state["clients"] = [self._client(widget)]
        monkeypatch.setattr(shutil, "which", lambda name: None)

        assert platform_impl.minimise(widget) is False

        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/" + name)

        assert platform_impl.minimise(widget) is True
        assert calls[-1] == ["omarchy-hyprland-window-minimize", "0xabc"]


def test_hyprland_leaves_what_is_behind_a_clear_overlay_sharp():
    from snipux.platform.linux.hyprland.overlay_rules import OverlayRules

    title = ["snipux-capture-overlay-DP_1"]
    widget = SimpleNamespace(
        windowTitle=lambda: title[0], setWindowTitle=lambda new: title.__setitem__(0, new)
    )
    rules = OverlayRules()

    rules.set_blur_behind(widget, False)
    rules.set_blur_behind(widget, False)
    assert title == ["snipux-capture-overlay-DP_1-clear"]
    # Still the window the placement rule is for.
    assert "(-clear)?$" in overlay_rule_code("DP-1")

    rules.set_blur_behind(widget, True)
    assert title == ["snipux-capture-overlay-DP_1"]
