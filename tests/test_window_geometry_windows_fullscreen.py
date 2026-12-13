"""Window mode over a full-screen game, on a desk whose second monitor sits
above the primary (negative y in virtual-desktop coordinates).

Reported: Window mode, a click on World of Warcraft in Windowed (Fullscreen)
on the primary, and the recording was of another window on the monitor
above. Every recorder records the rect a pick hands it, so a pick that
returns the window *behind* the game -- one centred on the monitor above --
records that monitor. These are the ways the game could be passed over.
"""

import sys

from PySide6.QtCore import QPointF, QRectF

from snipux.capture import WindowsWindowGeometryProvider
from snipux.capture.geometry import win32_window

from capture_fakes import FakeDwmapi, FakeUser32Windows, patch_windows_geometry_dll

# Physical pixels, at 100 %, so physical and logical agree.
PRIMARY = (0, 0, 1920, 1080)
ABOVE = (0, -1080, 1920, 0)

# A terminal behind the game, mostly on the monitor above and reaching
# down into the primary: its centre is on the monitor above.
BEHIND = {"hwnd": 9, "visible": True, "iconic": False,
          "rect": (100, -700, 1500, 300), "title": "herdr"}
# A point on the game, on the primary, inside the terminal's rect too.
ON_THE_GAME = QPointF(960, 100)


def _game(rect):
    return {"hwnd": 5, "visible": True, "iconic": False,
            "rect": rect, "title": "World of Warcraft"}


def _provider(monkeypatch, windows, bounds):
    monkeypatch.setattr(sys, "platform", "win32")
    # MonitorFromWindow: the monitor holding most of the window.
    monitors = {
        window["hwnd"]: PRIMARY if window["rect"][1] + window["rect"][3] >= 0 else ABOVE
        for window in windows
    }
    user32 = FakeUser32Windows(windows, monitors=monitors)
    patch_windows_geometry_dll(monkeypatch, user32, FakeDwmapi(frame_bounds=bounds))
    return WindowsWindowGeometryProvider()


class TestAClickOnAFullScreenGameTakesTheGame:
    def test_a_game_exactly_its_monitors_size(self, monkeypatch):
        provider = _provider(
            monkeypatch, [_game(PRIMARY), BEHIND], {5: PRIMARY, 9: BEHIND["rect"]}
        )

        assert provider.window_named_at(ON_THE_GAME) == (
            "World of Warcraft", QRectF(0, 0, 1920, 1080)
        )

    def test_a_game_a_little_larger_than_its_monitor(self, monkeypatch):
        # Its frame reaches past every edge of the monitor. It used to be
        # dropped as "larger than its monitor", and the click went through
        # it to the terminal behind, recorded from the monitor above.
        oversized = (-8, -8, 1928, 1088)
        provider = _provider(
            monkeypatch, [_game(oversized), BEHIND], {5: oversized, 9: BEHIND["rect"]}
        )

        assert provider.window_named_at(ON_THE_GAME) == (
            "World of Warcraft", QRectF(0, 0, 1920, 1080)
        )

    def test_an_overlay_clicks_pass_through_is_looked_through(self, monkeypatch):
        # What a launcher, chat app or graphics driver lays over a game:
        # topmost, layered and click-through, the size of the game.
        overlay = {"hwnd": 3, "visible": True, "iconic": False,
                   "rect": PRIMARY, "title": "Game overlay",
                   "ex_style": win32_window.WS_EX_LAYERED | win32_window.WS_EX_TRANSPARENT}
        provider = _provider(
            monkeypatch, [overlay, _game(PRIMARY), BEHIND],
            {3: PRIMARY, 5: PRIMARY, 9: BEHIND["rect"]},
        )

        assert provider.window_named_at(ON_THE_GAME)[0] == "World of Warcraft"

    def test_a_layered_window_that_takes_clicks_is_still_a_window(self, monkeypatch):
        # Layered alone is only translucency: it is clicked like any other.
        tooltip_like = {"hwnd": 3, "visible": True, "iconic": False,
                        "rect": (900, 50, 1100, 150), "title": "Translucent",
                        "ex_style": win32_window.WS_EX_LAYERED}
        provider = _provider(
            monkeypatch, [tooltip_like, _game(PRIMARY)], {3: tooltip_like["rect"], 5: PRIMARY}
        )

        assert provider.window_named_at(ON_THE_GAME)[0] == "Translucent"

    def test_snipuxs_own_overlay_is_not_the_window_under_the_click(self, monkeypatch):
        # Where the monitors differ in scale the overlay is a window per
        # monitor, each exactly its monitor's size, and in front of all.
        own = {"hwnd": 1, "visible": True, "iconic": False, "rect": PRIMARY,
               "title": "snipux", "pid": FakeUser32Windows.OWN_PID}
        provider = _provider(
            monkeypatch, [own, _game(PRIMARY), BEHIND],
            {1: PRIMARY, 5: PRIMARY, 9: BEHIND["rect"]},
        )

        assert provider.window_named_at(ON_THE_GAME)[0] == "World of Warcraft"

    def test_the_terminal_above_is_still_picked_where_it_is_in_front(self, monkeypatch):
        provider = _provider(
            monkeypatch, [_game(PRIMARY), BEHIND], {5: PRIMARY, 9: BEHIND["rect"]}
        )

        assert provider.window_named_at(QPointF(800, -500)) == (
            "herdr", QRectF(100, -700, 1400, 1000)
        )
