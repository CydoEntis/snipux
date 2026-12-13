"""Scroll in the chooser and on the overlay: offering it, and handing over."""

import pytest
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtTest import QTest

from overlay_support import make_frame, qapp  # noqa: F401
from platform_fakes import linux_platform
from snipux import capture, platform, setup_desktop
from snipux.capture import BackendRegistry, builders
from snipux.chooser import Chooser
from snipux.chooser.modes import mode_rows
from snipux.design import tokens
from snipux.overlay import OverlayWindow
from snipux.platform import windows

SCROLL = tokens.SCROLL_MODE


@pytest.fixture(autouse=True)
def _scrolls_here(monkeypatch):
    monkeypatch.setattr(platform.current, "follows_scrolling", lambda: True)
    monkeypatch.setattr(platform.current, "scrolling_unavailable_reason", lambda: "")


@pytest.fixture
def overlay():
    made = []

    def make(answer=None, **arguments):
        asked = []

        def on_requested(request):
            asked.append(request)
            return answer

        window = OverlayWindow(
            make_frame((800, 600), (800, 600), (-100, 50)),
            on_scrolling_requested=on_requested,
            **arguments,
        )
        window.show()
        window.asked = asked
        made.append(window)
        return window

    yield make
    for window in made:
        window.close()


def drag(window, start=(100, 100), end=(400, 350)):
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=QPoint(*start))
    QTest.mouseMove(window, QPoint(*end))
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=QPoint(*end))


class TestTheChooser:
    @staticmethod
    def _scroll_row(chooser):
        return next(row for row in mode_rows(chooser._choices) if row.value == SCROLL)

    def test_it_is_greyed_until_the_platform_has_answered(self):
        chooser = Chooser(parent=None)
        row = self._scroll_row(chooser)
        assert row.disabled and row.aside

    def test_greyed_it_says_why(self):
        chooser = Chooser(parent=None)
        chooser.set_scroll_available(False, "Not here")
        assert self._scroll_row(chooser).aside == "Not here"
        chooser.handle_key(ord("S"), "S")
        assert chooser.mode != SCROLL

    def test_it_is_for_screenshots_only(self):
        chooser = Chooser(parent=None)
        chooser.set_scroll_available(True)
        chooser.set_mode(SCROLL, announce=False)
        chooser.set_kind("record")
        assert chooser.mode != SCROLL
        assert self._scroll_row(chooser).disabled

    def test_the_overlay_seeds_it(self, overlay, monkeypatch):
        assert overlay().chooser._choices.scroll_reason is None
        monkeypatch.setattr(platform.current, "follows_scrolling", lambda: False)
        monkeypatch.setattr(
            platform.current, "scrolling_unavailable_reason", lambda: "No"
        )
        assert overlay().chooser._choices.scroll_reason == "No"


class TestHandingOver:
    def test_the_region_goes_in_absolute_coordinates_and_the_overlay_closes(
        self, overlay
    ):
        window = overlay()
        window.choosing.on_mode(SCROLL)
        window.commit_selection(QRect(100, 100, 300, 250))
        (request,) = window.asked
        assert request.region == QRectF(0, 150, 300, 250)
        assert not window.isVisible()

    def test_a_drag_hands_it_over_too(self, overlay):
        window = overlay()
        window.choosing.on_mode(SCROLL)
        drag(window)
        assert len(window.asked) == 1

    def test_the_key_chooses_it(self, overlay):
        window = overlay()
        window.chooser.handle_key(ord("S"), "S", Qt.KeyboardModifier.ShiftModifier)
        drag(window)
        assert len(window.asked) == 1

    def test_it_says_what_should_happen_afterwards(self, overlay):
        window = overlay()
        window.chooser.set_after("save")
        window.choosing.on_mode(SCROLL)
        window.commit_selection(QRect(100, 100, 300, 250))
        assert window.asked[0].outcome == "save"

    @pytest.mark.parametrize("readable", [True, False])
    def test_hide_sensitive_goes_with_it_where_it_can_be_done(
        self, overlay, monkeypatch, readable
    ):
        monkeypatch.setattr(platform.current, "recognizes_text", lambda: readable)
        window = overlay()
        window.chooser.set_hide_sensitive(True)
        window.choosing.on_mode(SCROLL)
        window.commit_selection(QRect(100, 100, 300, 250))
        assert window.asked[0].hide_sensitive is readable

    def test_instant_does_not_finish_a_plain_snip_as_well(self, overlay, monkeypatch):
        captured = []
        monkeypatch.setattr(setup_desktop, "load_after_capture", lambda cd=None: "instant")
        window = overlay(on_captured=lambda *a, **k: captured.append(a))
        window.choosing.on_mode(SCROLL)
        window.commit_selection(QRect(100, 100, 300, 250))
        assert len(window.asked) == 1 and captured == []

    def test_refused_it_stays_with_the_region_and_the_reason(self, overlay):
        window = overlay(answer="No room")
        window.choosing.on_mode(SCROLL)
        window.commit_selection(QRect(100, 100, 300, 250))
        assert window.isVisible()
        assert window.selection.rect == QRect(100, 100, 300, 250)
        assert window.notices.toast._text_label.text() == "No room"

    def test_the_delay_comes_first_and_then_the_same_region(self, overlay):
        frame = make_frame((800, 600), (800, 600), (-100, 50))

        class Grab(capture.CaptureBackend):
            def name(self):
                return "grab"

            def is_available(self):
                return True

            def capture(self):
                return frame

        window = overlay(registry=BackendRegistry([Grab()]))
        window.choosing.on_mode(SCROLL)
        window.delayed.set_delay("3s")
        drag(window)
        assert window.asked == [] and window.counting_down
        window.delayed.finish()
        assert len(window.asked) == 1

    def test_region_is_not_scrolled_after_a_turn_through_record(self, overlay):
        window = overlay()
        window.choosing.on_mode(SCROLL)
        window.chooser.set_kind("record")
        window.chooser.set_kind("stills")
        window.commit_selection(QRect(100, 100, 300, 250))
        assert window.asked == []

    def test_region_is_still_a_snip(self, overlay):
        window = overlay()
        drag(window)
        assert window.asked == [] and window.isVisible()

    def test_from_the_bars_menu_a_new_region_is_framed(self, overlay):
        window = overlay()
        drag(window)
        window.picking.select_mode(SCROLL)
        assert window.selection.rect is None

    def test_from_the_bars_menu_where_it_cannot_be_done(self, overlay, monkeypatch):
        monkeypatch.setattr(platform.current, "follows_scrolling", lambda: False)
        monkeypatch.setattr(
            platform.current, "scrolling_unavailable_reason", lambda: "Not here"
        )
        window = overlay()
        drag(window)
        window.picking.select_mode(SCROLL)
        assert window.picking.mode == tokens.CAPTURE_MODES[0][0]
        assert window.notices.toast._text_label.text() == "Not here"


class _Backend(capture.CaptureBackend):
    def __init__(self, unnoticed):
        self._unnoticed = unnoticed

    def name(self):
        return "backend"

    def is_available(self):
        return True

    def is_unnoticed(self):
        return self._unnoticed

    def capture(self):
        raise AssertionError("asking must not grab")


class TestWhereItCanBeDone:
    def linux(self, monkeypatch, session, *, hyprland=False, unnoticed=True):
        found = linux_platform(
            monkeypatch, session=session, qt_platform={"x11": "xcb"}.get(session, session)
        )
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: hyprland)
        monkeypatch.setattr(
            found,
            "build_capture_registry",
            lambda: BackendRegistry([_Backend(unnoticed)]),
        )
        return found

    def test_on_x11(self, monkeypatch):
        found = self.linux(monkeypatch, "x11")
        assert found.follows_scrolling()
        assert found.scrolling_unavailable_reason() == ""

    def test_on_hyprland_with_grim(self, monkeypatch):
        assert self.linux(monkeypatch, "wayland", hyprland=True).follows_scrolling()

    def test_on_hyprland_without_it_says_what_to_install(self, monkeypatch):
        found = self.linux(monkeypatch, "wayland", hyprland=True, unnoticed=False)
        assert not found.follows_scrolling()
        assert "grim" in found.scrolling_unavailable_reason()

    @pytest.mark.parametrize("unnoticed", [True, False])
    def test_not_on_another_wayland_desktop(self, monkeypatch, unnoticed):
        found = self.linux(monkeypatch, "wayland", unnoticed=unnoticed)
        assert not found.follows_scrolling()
        assert "Wayland" in found.scrolling_unavailable_reason()

    def test_on_windows(self):
        found = windows.WindowsPlatform()
        assert found.follows_scrolling()
        assert found.scrolling_unavailable_reason() == ""

    def test_by_default_not(self):
        assert platform.Platform.follows_scrolling(platform.current) is False
        assert platform.Platform.scrolling_unavailable_reason(platform.current)

    @pytest.mark.parametrize(
        "session, names",
        [("x11", {"qt-native"}), ("wayland", {"kwin-screenshot", "grim"})],
    )
    def test_only_these_go_unnoticed_on_linux(self, monkeypatch, session, names):
        # Never the portal or the shell helper: one asks, both may flash.
        # KWin's is a D-Bus call and a pipe, and answers only on Plasma.
        monkeypatch.setattr(builders, "detect_session_type", lambda: session)
        registry = capture.build_linux_registry()
        assert len(registry) > 1
        assert {each.name() for each in registry if each.is_unnoticed()} == names
