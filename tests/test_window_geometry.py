"""Where the windows are, on X11 and Hyprland, and what every provider answers."""

import os
import shutil
import subprocess
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtWidgets import QApplication

from snipux.app import registries
from snipux.capture import (
    HyprlandWindowGeometryProvider,
    X11WindowGeometryProvider,
    XwininfoWindowGeometryProvider,
)
from snipux.capture.geometry import x11_active

from capture_fakes import set_session_type


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # QPixmap/QPainter (used by the Qt-native X11 backend and its test
    # doubles below) crash without a live QGuiApplication, even offscreen —
    # unlike plain QImage, which the rest of this file uses fine without one.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestHyprlandWindowGeometryProvider:
    CLIENTS = """[
      {"mapped":true,"hidden":false,"at":[1920,38],"size":[1200,800],
       "title":"Terminal","class":"ghostty","focusHistoryID":0},
      {"mapped":true,"hidden":false,"at":[4480,180],"size":[900,700],
       "title":"Browser","class":"chromium","focusHistoryID":1},
      {"mapped":true,"hidden":false,"at":[0,0],"size":[100,100],
       "title":"snipux","class":"snipux","focusHistoryID":2},
      {"mapped":true,"hidden":false,"visible":false,"at":[0,0],"size":[100,100],
       "title":"Hidden","class":"hidden","focusHistoryID":3},
      {"mapped":true,"hidden":false,"visible":true,"at":[0,0],"size":[1920,1080],
       "title":"omarchy-screensaver","class":"org.omarchy.screensaver","focusHistoryID":4}
    ]"""

    def _provider(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/hyprctl")
        return HyprlandWindowGeometryProvider()

    def test_lists_real_clients_in_stacking_order_and_excludes_snipux(self, monkeypatch):
        provider = self._provider(monkeypatch)
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(stdout=self.CLIENTS, returncode=0),
        )

        assert provider.list_windows() == [
            ("Terminal", QRectF(1920, 38, 1200, 800)),
            ("Browser", QRectF(4480, 180, 900, 700)),
        ]
        assert provider.window_named_at(QPointF(2000, 100)) == (
            "Terminal",
            QRectF(1920, 38, 1200, 800),
        )

    def test_reads_the_active_window(self, monkeypatch):
        provider = self._provider(monkeypatch)
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(
                stdout='{"at":[10,20],"size":[800,600],"title":"Editor"}',
                returncode=0,
            ),
        )

        assert provider.active_window() == ("Editor", QRectF(10, 20, 800, 600))

    def test_is_only_available_in_a_hyprland_wayland_session(self, monkeypatch):
        provider = self._provider(monkeypatch)
        assert provider.is_available()
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
        monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
        assert not provider.is_available()


class TestX11WindowGeometryProvider:
    WMCTRL_STDOUT = (
        "0x02c00003  0 1920 0   1024 768 host1 Firefox\n"
        "0x02c00007  0 100  200 640  480 host1 Terminal — bash\n"
    )

    def test_list_windows_parses_titles_and_geometry(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda b: "/usr/bin/wmctrl")
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: Mock(stdout=self.WMCTRL_STDOUT, returncode=0),
        )

        windows = X11WindowGeometryProvider().list_windows()

        assert windows == [
            ("Firefox", QRectF(1920, 0, 1024, 768)),
            ("Terminal — bash", QRectF(100, 200, 640, 480)),
        ]

    def test_list_windows_is_empty_when_wmctrl_missing(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda b: None)

        assert X11WindowGeometryProvider().list_windows() == []

    def test_list_windows_is_empty_when_wmctrl_fails(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda b: "/usr/bin/wmctrl")

        def raising_run(*a, **k):
            raise subprocess.CalledProcessError(1, ["wmctrl"])

        monkeypatch.setattr(subprocess, "run", raising_run)

        assert X11WindowGeometryProvider().list_windows() == []

    def test_window_at_returns_the_containing_rect_or_none(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda b: "/usr/bin/wmctrl")
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: Mock(stdout=self.WMCTRL_STDOUT, returncode=0),
        )
        provider = X11WindowGeometryProvider()

        assert provider.window_at(QPointF(200, 300)) == QRectF(100, 200, 640, 480)
        assert provider.window_at(QPointF(5, 5)) is None

    def test_window_at_reuses_cached_list_within_the_cache_window(self, monkeypatch):
        # overlay.py's window mode calls window_at() once per mouseMoveEvent
        # — far more often than a process can be spawned and reaped — so a
        # burst of calls close together in time must not spawn `wmctrl`
        # more than once, or hover-highlight would stutter behind the
        # cursor (see REVIEW.md).
        monkeypatch.setattr(shutil, "which", lambda b: "/usr/bin/wmctrl")
        run = Mock(return_value=Mock(stdout=self.WMCTRL_STDOUT, returncode=0))
        monkeypatch.setattr(subprocess, "run", run)
        clock = [100.0]
        monkeypatch.setattr(time, "monotonic", lambda: clock[0])
        provider = X11WindowGeometryProvider()

        provider.window_at(QPointF(200, 300))
        clock[0] += 0.05
        provider.window_at(QPointF(5, 5))
        clock[0] += 0.05
        provider.window_at(QPointF(1920, 0))

        assert run.call_count == 1

    def test_list_windows_refetches_once_the_cache_expires(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda b: "/usr/bin/wmctrl")
        run = Mock(return_value=Mock(stdout=self.WMCTRL_STDOUT, returncode=0))
        monkeypatch.setattr(subprocess, "run", run)
        clock = [100.0]
        monkeypatch.setattr(time, "monotonic", lambda: clock[0])
        provider = X11WindowGeometryProvider()

        provider.list_windows()
        clock[0] += X11WindowGeometryProvider._CACHE_SECONDS + 0.01
        provider.list_windows()

        assert run.call_count == 2

    def test_is_available_requires_x11_and_the_binary(self, monkeypatch):
        provider = X11WindowGeometryProvider()

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(shutil, "which", lambda b: "/usr/bin/wmctrl")
        assert provider.is_available() is True

        monkeypatch.setattr(shutil, "which", lambda b: None)
        assert provider.is_available() is False

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(shutil, "which", lambda b: "/usr/bin/wmctrl")
        assert provider.is_available() is False


class TestHyprlandActiveWindowCache:
    def test_overlays_built_together_share_one_hyprctl_query(self, monkeypatch):
        provider = HyprlandWindowGeometryProvider()
        clock = [10.0]
        monkeypatch.setattr(time, "monotonic", lambda: clock[0])
        calls = []

        def query(command):
            calls.append(command)
            return {"title": "term", "class": "kitty", "at": [0, 0], "size": [100, 50]}

        monkeypatch.setattr(provider, "_query", query)

        # One overlay per screen, all built before snipux is on screen.
        answers = [provider.active_window() for _ in range(3)]
        assert calls == ["activewindow"]
        assert answers[0] == ("term", QRectF(0, 0, 100, 50))

        # The next snip asks again: focus will have moved by then.
        clock[0] += 3.0
        provider.active_window()
        assert calls == ["activewindow", "activewindow"]


class TestXwininfoWindowGeometryProvider:
    """Window mode's fallback for X11 sessions without `wmctrl`.

    `wmctrl` is not installed by default on Ubuntu, so without this the mode
    was in the menu, picking it did nothing visible, and the only clue was a
    toast -- indistinguishable from the feature being broken.
    """

    SAMPLE = (
        '  0x3400011 "Terminal": ("terminal" "Terminal")  866x629+10+20  +504+215\n'
        '  0x400007 "mutter guard window": ()  6400x1440+0+0  +0+0\n'
        '  0x2200004 "tiny": ()  1x1+0+0  +0+0\n'
        '  0x2200005 "Brave": ("brave" "Brave")  1920x1080+0+0  +0+201\n'
    )

    def _provider(self, monkeypatch, stdout=SAMPLE):
        provider = XwininfoWindowGeometryProvider()
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/xwininfo")
        monkeypatch.setattr(
            subprocess, "run",
            lambda *a, **k: SimpleNamespace(stdout=stdout, returncode=0),
        )
        return provider

    def test_it_reads_absolute_geometry(self, monkeypatch):
        provider = self._provider(monkeypatch)

        windows = dict(provider.list_windows())

        assert windows["Terminal"] == QRectF(504, 215, 866, 629)

    def test_the_compositors_backdrop_is_not_a_window(self, monkeypatch):
        # It spans the whole desktop and sits above everything, so left in
        # the list it would be the answer to every hover.
        provider = self._provider(monkeypatch)

        assert "mutter guard window" not in dict(provider.list_windows())

    def test_helper_windows_are_dropped(self, monkeypatch):
        provider = self._provider(monkeypatch)

        assert "tiny" not in dict(provider.list_windows())

    # -- what counts as a window ----------------------------------------
    #
    # `xwininfo -root -children` is every direct child of the root, which is
    # a far wider net than "windows a user might capture". On a stock GNOME
    # desktop it returns three `Desktop Icons` windows -- one per monitor,
    # each covering its whole monitor *including* the shell bar -- so
    # hovering empty desktop offered the entire monitor as a window to
    # record. Reported as "why is it showing this region as a window? its
    # not a window".

    CLIENTS = "_NET_CLIENT_LIST(WINDOW): window id # 0x3400011, 0x2200005\n"

    def _routed(self, monkeypatch, *, children, clients=CLIENTS, types=None):
        """A `subprocess.run` that answers per command, so a test can tell
        the window list apart from the two `xprop` queries -- the existing
        fixture answers every call with the same stdout, which would let
        either filter pass without doing anything.
        """
        types = types or {}

        def run(argv, *a, **k):
            if argv[0] == "xwininfo":
                return SimpleNamespace(stdout=children, returncode=0)
            if argv[:2] == ["xprop", "-root"]:
                return SimpleNamespace(stdout=clients, returncode=0)
            if argv[:2] == ["xprop", "-id"]:
                kind = types.get(argv[2], "_NET_WM_WINDOW_TYPE_NORMAL")
                return SimpleNamespace(
                    stdout=f"_NET_WM_WINDOW_TYPE(ATOM) = {kind}\n", returncode=0
                )
            raise AssertionError(f"unexpected command {argv!r}")

        monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr(subprocess, "run", run)
        return XwininfoWindowGeometryProvider()

    def test_a_window_the_manager_does_not_list_is_not_offered(self, monkeypatch):
        # 200x200 helpers named after their app are real X children and are
        # not applications.
        children = self.SAMPLE + (
            '  0x9900001 "brave": ("brave" "Brave")  200x200+0+0  +0+0\n'
        )
        provider = self._routed(monkeypatch, children=children)

        assert "brave" not in dict(provider.list_windows())
        assert "Terminal" in dict(provider.list_windows())

    def test_the_desktop_is_not_a_window_even_though_it_is_managed(self, monkeypatch):
        # GNOME's desktop is a genuine managed window, so the client list
        # alone does not exclude it -- `_NET_WM_WINDOW_TYPE` does.
        children = self.SAMPLE + (
            '  0x2600003 "Desktop Icons 1": ("gjs" "Gjs")  1920x1080+0+0  +0+201\n'
        )
        provider = self._routed(
            monkeypatch,
            children=children,
            clients="_NET_CLIENT_LIST(WINDOW): window id # 0x3400011, 0x2600003\n",
            types={"0x2600003": "_NET_WM_WINDOW_TYPE_DESKTOP"},
        )

        assert "Desktop Icons 1" not in dict(provider.list_windows())

    def test_a_windows_type_is_asked_once_not_once_per_hover(self, monkeypatch):
        # `list_windows()` runs on every pointer move in Window mode, and a
        # window's type never changes.
        asked = []

        def run(argv, *a, **k):
            if argv[0] == "xwininfo":
                return SimpleNamespace(stdout=self.SAMPLE, returncode=0)
            if argv[:2] == ["xprop", "-root"]:
                return SimpleNamespace(stdout=self.CLIENTS, returncode=0)
            asked.append(argv[2])
            return SimpleNamespace(
                stdout="_NET_WM_WINDOW_TYPE(ATOM) = _NET_WM_WINDOW_TYPE_NORMAL\n",
                returncode=0,
            )

        monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr(subprocess, "run", run)
        provider = XwininfoWindowGeometryProvider()

        provider.list_windows()
        first = len(asked)
        provider._cache = None
        provider.list_windows()

        assert first > 0
        assert len(asked) == first

    def test_ids_are_compared_on_value_not_spelling(self, monkeypatch):
        # xprop pads to 0x03400011 where xwininfo prints 0x3400011, and
        # comparing the two spellings finds nothing at all.
        provider = self._routed(
            monkeypatch,
            children=self.SAMPLE,
            clients="_NET_CLIENT_LIST(WINDOW): window id # 0x03400011\n",
        )

        assert "Terminal" in dict(provider.list_windows())

    def test_without_xprop_the_old_weaker_filtering_still_applies(self, monkeypatch):
        # A window manager that publishes no client list is not one where
        # every window is unmanaged -- offering nothing would be worse than
        # offering too much.
        monkeypatch.setattr(
            shutil, "which",
            lambda name: None if name == "xprop" else f"/usr/bin/{name}",
        )
        monkeypatch.setattr(
            subprocess, "run",
            lambda *a, **k: SimpleNamespace(stdout=self.SAMPLE, returncode=0),
        )
        provider = XwininfoWindowGeometryProvider()

        windows = dict(provider.list_windows())

        assert "Terminal" in windows
        assert "tiny" not in windows  # the size floor still runs

    def test_the_topmost_window_wins_a_hover(self, monkeypatch):
        # xwininfo lists children bottom-of-stack first, so the list has to
        # be reversed or a hover resolves to whatever is underneath.
        provider = self._provider(monkeypatch)

        assert provider.list_windows()[0][0] == "Brave"

    def test_a_miss_returns_none(self, monkeypatch):
        provider = self._provider(monkeypatch)

        assert provider.window_at(QPointF(99999, 99999)) is None

    def test_a_failing_xwininfo_yields_no_windows_rather_than_raising(self, monkeypatch):
        provider = XwininfoWindowGeometryProvider()
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/xwininfo")

        def boom(*args, **kwargs):
            raise OSError("nope")

        monkeypatch.setattr(subprocess, "run", boom)

        assert provider.list_windows() == []

    def test_it_is_unavailable_without_xwininfo(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: None)

        assert not XwininfoWindowGeometryProvider().is_available()


class TestGeometryProviderSurface:
    """Every concrete provider answers everything overlay.py calls on one.

    These providers duck-type `overlay.GeometryProvider` rather than
    subclass it -- overlay.py already imports `Frame` from this module, so
    importing the ABC back would be a cycle (see each class docstring).
    The cost is that the ABC's *defaulted* methods are not inherited:
    adding one there gives every provider written as a subclass a working
    default and every provider here nothing at all.

    That is not hypothetical. `browser_viewport` shipped on
    `WindowsWindowGeometryProvider` alone while
    `OverlayWindow.__init__` called it on every capture, so on X11 every
    snip raised AttributeError before the overlay was ever shown. The rest
    of the suite missed it because its provider doubles either subclass the
    ABC or stub the method, which is exactly what a real one does not do.
    """

    # The list the app really picks from, so a provider added there is held
    # to this without anyone adding it here as well.
    PROVIDERS = registries.geometry_provider_classes()

    @staticmethod
    def _overlay_calls() -> list[str]:
        # Taken from the ABC rather than hard-coded, so a method added to
        # `GeometryProvider` later is one this test starts demanding on
        # its own -- including from a macOS provider that does not exist
        # yet.
        from snipux.overlay import GeometryProvider

        return [
            name
            for name, value in vars(GeometryProvider).items()
            if not name.startswith("_") and callable(value)
        ]

    @pytest.mark.parametrize("provider_cls", PROVIDERS, ids=lambda c: c.__name__)
    def test_implements_everything_the_overlay_calls(self, provider_cls):
        missing = [
            name for name in self._overlay_calls() if not hasattr(provider_cls, name)
        ]

        assert missing == []

    @pytest.mark.parametrize(
        "provider_cls",
        (X11WindowGeometryProvider, XwininfoWindowGeometryProvider),
        ids=lambda c: c.__name__,
    )
    def test_the_linux_providers_report_no_browser_viewport(self, provider_cls):
        # None is the answer that greys Browser mode out. Neither `wmctrl`
        # nor `xwininfo` reports where a browser's chrome stops and its
        # page begins, so "cannot tell" is the truth here, and it has to be
        # said out loud rather than left to the ABC's default.
        assert provider_cls().browser_viewport() is None


def _xwininfo_output(win_id, title, x, y, width, height, map_state="IsViewable"):
    """`xwininfo -id` output, laid out line for line as the real tool
    prints it (captured on GNOME 46 X11), so the parser has to find its
    four numbers among all the lines it does not want."""
    return (
        f"\nxwininfo: Window id: {win_id} \"{title}\"\n\n"
        f"  Absolute upper-left X:  {x}\n"
        f"  Absolute upper-left Y:  {y}\n"
        f"  Relative upper-left X:  {x}\n"
        f"  Relative upper-left Y:  {y}\n"
        f"  Width: {width}\n"
        f"  Height: {height}\n"
        "  Depth: 32\n"
        "  Visual: 0x82\n"
        "  Visual Class: TrueColor\n"
        "  Border width: 0\n"
        "  Class: InputOutput\n"
        "  Colormap: 0x2800001 (not installed)\n"
        "  Bit Gravity State: NorthWestGravity\n"
        "  Window Gravity State: NorthWestGravity\n"
        "  Backing Store State: NotUseful\n"
        "  Save Under State: no\n"
        f"  Map State: {map_state}\n"
        "  Override Redirect State: no\n"
        f"  Corners:  +{x}+{y}  -0+{y}  -0-0  +{x}-0\n"
        f"  -geometry {width}x{height}+{x}+{y}\n\n"
    )


def _xprop_output(pid, state="", window_type="_NET_WM_WINDOW_TYPE_NORMAL",
                  frame=None, gtk_frame=None, title="Window"):
    """`xprop -id ... _NET_WM_PID _NET_WM_STATE _NET_WM_WINDOW_TYPE
    _NET_FRAME_EXTENTS _GTK_FRAME_EXTENTS _NET_WM_NAME`, in the real tool's
    format -- including the trailing space after an empty state and the
    `not found.` line for a property a window does not set."""
    lines = [
        f"_NET_WM_PID(CARDINAL) = {pid}",
        f"_NET_WM_STATE(ATOM) = {state}",
        f"_NET_WM_WINDOW_TYPE(ATOM) = {window_type}",
        "_NET_FRAME_EXTENTS:  not found." if frame is None
        else f"_NET_FRAME_EXTENTS(CARDINAL) = {frame}",
        "_GTK_FRAME_EXTENTS:  not found." if gtk_frame is None
        else f"_GTK_FRAME_EXTENTS(CARDINAL) = {gtk_frame}",
        f'_NET_WM_NAME(UTF8_STRING) = "{title}"',
    ]
    return "\n".join(lines) + "\n"


class TestX11ActiveWindow:
    """Active window on X11: `_NET_ACTIVE_WINDOW` names the window, `xprop`
    says whose it is and what frame it has, and `xwininfo -id` measures it.

    Every number below was read off a live GNOME 46 X11 desktop; only the
    window titles are made up. Driven through a fake `subprocess.run`, so
    nothing here depends on what is focused on the machine running it.
    """

    WIN_ID = "0x3800004"

    @pytest.fixture(autouse=True)
    def _x11_with_tools(self, monkeypatch):
        set_session_type(monkeypatch, "x11")
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")

    def _answer(self, monkeypatch, props="", info="", active=WIN_ID, calls=None):
        def fake_run(argv, **kwargs):
            if calls is not None:
                calls.append(argv)
            if argv[:2] == ["xprop", "-root"]:
                stdout = f"_NET_ACTIVE_WINDOW(WINDOW): window id # {active}\n"
            elif argv[:3] == ["xprop", "-id", active]:
                stdout = props
            elif argv[:3] == ["xwininfo", "-id", active]:
                stdout = info
            else:
                raise AssertionError(f"unexpected command {argv!r}")
            return Mock(stdout=stdout, returncode=0)

        monkeypatch.setattr(subprocess, "run", fake_run)

    def test_a_server_side_title_bar_is_part_of_the_frame(self, monkeypatch):
        # Slack, decorated by mutter: the client window starts below the
        # 37px title bar, and `_NET_FRAME_EXTENTS` is how much to add back.
        self._answer(
            monkeypatch,
            props=_xprop_output(11716, frame="0, 0, 37, 0", title="general - Slack"),
            info=_xwininfo_output(self.WIN_ID, "general - Slack", 2332, 327, 1199, 778),
        )

        assert x11_active.active_window() == (
            "general - Slack", QRectF(2332, 290, 1199, 815)
        )

    def test_a_client_drawn_shadow_is_not_part_of_the_frame(self, monkeypatch):
        # Nautilus draws its own frame and shadow inside its own window, so
        # the X11 rect is 122px wider than anything anyone sees.
        self._answer(
            monkeypatch,
            props=_xprop_output(3314800, gtk_frame="61, 61, 55, 67", title="Trash"),
            info=_xwininfo_output(self.WIN_ID, "Trash", 1909, 27, 1351, 996),
        )

        assert x11_active.active_window() == ("Trash", QRectF(1970, 82, 1229, 874))

    def test_a_maximised_window_is_taken_whole(self, monkeypatch):
        self._answer(
            monkeypatch,
            props=_xprop_output(
                3393719,
                state="_NET_WM_STATE_MAXIMIZED_HORZ, _NET_WM_STATE_MAXIMIZED_VERT",
                title="Example - Brave",
            ),
            info=_xwininfo_output(self.WIN_ID, "Example - Brave", 4480, 188, 1920, 1080),
        )

        assert x11_active.active_window() == (
            "Example - Brave", QRectF(4480, 188, 1920, 1080)
        )

    def test_a_window_of_this_process_is_never_the_answer(self, monkeypatch):
        # Snipux's own windows, whichever is focused: the overlay asks
        # before it is shown, but Settings or a review window can be in
        # front when a snip starts.
        self._answer(
            monkeypatch,
            props=_xprop_output(os.getpid(), title="snipux"),
            info=_xwininfo_output(self.WIN_ID, "snipux", 0, 0, 800, 600),
        )

        assert x11_active.active_window() is None

    def test_nothing_focused_asks_nothing_more(self, monkeypatch):
        calls = []
        self._answer(monkeypatch, active="0x0", calls=calls)

        assert x11_active.active_window() is None
        assert calls == [["xprop", "-root", "_NET_ACTIVE_WINDOW"]]

    def test_a_window_manager_that_does_not_say_is_none(self, monkeypatch):
        monkeypatch.setattr(
            subprocess, "run",
            lambda *a, **k: Mock(stdout="_NET_ACTIVE_WINDOW:  not found.\n", returncode=0),
        )

        assert x11_active.active_window() is None

    def test_the_desktop_is_not_a_window_to_take(self, monkeypatch):
        # Clicking the desktop on GNOME focuses its desktop-icons window,
        # which covers the whole monitor, top bar included.
        self._answer(
            monkeypatch,
            props=_xprop_output(
                3861348,
                state="_NET_WM_STATE_SKIP_PAGER, _NET_WM_STATE_SKIP_TASKBAR, _NET_WM_STATE_STICKY",
                window_type="_NET_WM_WINDOW_TYPE_DESKTOP",
                title="Desktop Icons 1",
            ),
            info=_xwininfo_output(self.WIN_ID, "Desktop Icons 1", 4480, 188, 1920, 1080),
        )

        assert x11_active.active_window() is None

    def test_a_minimised_window_is_not_taken_though_x11_calls_it_viewable(self, monkeypatch):
        self._answer(
            monkeypatch,
            props=_xprop_output(
                1232169, state="_NET_WM_STATE_HIDDEN, _NET_WM_STATE_STICKY",
                frame="0, 0, 37, 0", title="Software Updater",
            ),
            info=_xwininfo_output(self.WIN_ID, "Software Updater", 637, 674, 645, 208),
        )

        assert x11_active.active_window() is None

    def test_an_unmapped_window_is_not_taken(self, monkeypatch):
        self._answer(
            monkeypatch,
            props=_xprop_output(4242),
            info=_xwininfo_output(self.WIN_ID, "Window", 0, 0, 800, 600, map_state="IsUnMapped"),
        )

        assert x11_active.active_window() is None

    @pytest.mark.parametrize("missing", ["xprop", "xwininfo"])
    def test_a_missing_tool_is_none_rather_than_an_error(self, monkeypatch, missing):
        monkeypatch.setattr(
            shutil, "which",
            lambda binary: None if binary == missing else f"/usr/bin/{binary}",
        )

        assert x11_active.active_window() is None

    @pytest.mark.parametrize(
        "error",
        [subprocess.CalledProcessError(1, ["xprop"]), subprocess.TimeoutExpired(["xprop"], 2), OSError()],
        ids=["fails", "hangs", "cannot-run"],
    )
    def test_a_failing_query_is_none_rather_than_an_error(self, monkeypatch, error):
        def raising_run(*a, **k):
            raise error

        monkeypatch.setattr(subprocess, "run", raising_run)

        assert x11_active.active_window() is None

    def test_wayland_cannot_name_another_apps_window_and_does_not_try(self, monkeypatch):
        # Xwayland's `_NET_ACTIVE_WINDOW` only ever knows about other X11
        # clients, so an answer from it would be wrong, not partial.
        set_session_type(monkeypatch, "wayland")
        calls = []
        self._answer(monkeypatch, calls=calls)

        assert x11_active.active_window() is None
        assert calls == []

    @pytest.mark.parametrize(
        "provider_cls",
        (X11WindowGeometryProvider, XwininfoWindowGeometryProvider),
        ids=lambda c: c.__name__,
    )
    def test_both_x11_providers_answer_with_it(self, monkeypatch, provider_cls):
        self._answer(
            monkeypatch,
            props=_xprop_output(11716, frame="0, 0, 37, 0", title="general - Slack"),
            info=_xwininfo_output(self.WIN_ID, "general - Slack", 2332, 327, 1199, 778),
        )

        assert provider_cls().active_window() == (
            "general - Slack", QRectF(2332, 290, 1199, 815)
        )


class TestTheHoverPathQueriesCannotHang:
    """`window_at`/`window_named_at` run from mouseMoveEvent while Window
    mode is armed -- on the UI thread, on every cache miss. Without a
    timeout an X server that stops answering wedges the pointer mid-drag
    rather than merely finding no windows. Every other X11 query in the
    module already passed one.
    """

    def _run_recording(self, monkeypatch):
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command[0], kwargs.get("timeout")))
            raise OSError("not really running this")

        monkeypatch.setattr(subprocess, "run", fake_run)
        monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
        return calls

    def test_wmctrl_is_given_a_timeout(self, monkeypatch):
        calls = self._run_recording(monkeypatch)
        provider = X11WindowGeometryProvider()

        provider.list_windows()

        assert calls, "wmctrl was never run"
        assert all(timeout is not None for _name, timeout in calls), calls

    def test_xwininfo_is_given_a_timeout(self, monkeypatch):
        calls = self._run_recording(monkeypatch)
        provider = XwininfoWindowGeometryProvider()

        provider.list_windows()

        assert calls, "xwininfo was never run"
        assert all(timeout is not None for _name, timeout in calls), calls
