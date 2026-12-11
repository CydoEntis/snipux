"""What Linux does behind the platform seam.

`LinuxPlatform` is a thin adapter onto `snipux.setup_desktop`, which already
has its own, much larger test suite (test_setup_desktop.py) covering the
actual `.desktop`/gsettings/XDG behaviour -- these tests only prove the
adapter forwards to the right function with the right arguments and hands
back what it returned, not that behaviour again.
"""

import json
import os
import pathlib
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QGuiApplication

from snipux import __version__, dbus, log, recording, setup_desktop
from snipux.platform import darwin, linux, linux_appimage, package, Platform
from snipux.platform.linux import notifications

from conftest import REAL_LINUX_NOTIFY


class TestLinuxPlatform:
    """`LinuxPlatform` forwards each operation to `setup_desktop`'s existing
    (separately-tested) implementation and returns exactly what it reports.
    """

    def test_install_desktop_integration_delegates_to_run_setup(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            setup_desktop, "run_setup", lambda **kwargs: calls.append(kwargs) or 0
        )

        result = linux.LinuxPlatform().install_desktop_integration(shortcut="Alt+Print")

        assert result == 0
        assert [call["shortcut"] for call in calls] == ["Alt+Print"]

    @pytest.mark.parametrize(
        "report, problem",
        [
            ("Bound Super+Shift+S to run: snipux --snip", None),
            ("Super+Shift+S is already bound by Snipux in /h/hyprland.conf.", None),
            (
                "Super+Shift+S is already bound in /h/hyprland.conf; Snipux left it unchanged.",
                "Super+Shift+S is already bound in /h/hyprland.conf; Snipux left it unchanged.",
            ),
            ("Note: gsettings not found", "gsettings not found"),
        ],
    )
    def test_setup_says_whether_the_shortcut_was_bound(self, monkeypatch, report, problem):
        monkeypatch.setattr(
            setup_desktop,
            "run_setup",
            lambda *, on_bound, **_asked: on_bound(report, None, None) or 0,
        )
        current = linux.LinuxPlatform()

        assert current.install_desktop_integration() == 0
        assert current.shortcut_problem == problem

    def test_install_desktop_integration_propagates_a_nonzero_exit_code(self, monkeypatch):
        monkeypatch.setattr(setup_desktop, "run_setup", lambda **kwargs: 1)

        assert linux.LinuxPlatform().install_desktop_integration() == 1

    def test_install_editor_integration_writes_only_the_editors_entries(self, monkeypatch):
        monkeypatch.setattr(setup_desktop, "run_setup", lambda **kwargs: pytest.fail("not all of it"))
        calls = []
        monkeypatch.setattr(
            setup_desktop, "install_editor_entries", lambda: calls.append("called") or 0
        )

        assert linux.LinuxPlatform().install_editor_integration() == 0
        assert calls == ["called"]

    def test_remove_desktop_integration_delegates_to_run_remove(self, monkeypatch):
        calls = []
        monkeypatch.setattr(setup_desktop, "run_remove", lambda: calls.append("called") or 0)

        result = linux.LinuxPlatform().remove_desktop_integration()

        assert result == 0
        assert calls == ["called"]

    def test_bind_shortcut_binds_via_the_located_console_script(self, monkeypatch, tmp_path):
        monkeypatch.setattr(setup_desktop.hyprland, "is_hyprland_session", lambda: False)
        exec_path = tmp_path / "snipux"
        monkeypatch.setattr(setup_desktop, "find_console_script", lambda: exec_path)
        calls = []
        monkeypatch.setattr(
            setup_desktop.gnome,
            "bind_gnome_shortcut",
            lambda path, shortcut=None, **_kwargs: calls.append((path, shortcut)) or "bound it",
        )

        result = linux.LinuxPlatform().bind_shortcut("Alt+Print")

        assert result == "bound it"
        assert calls == [(exec_path, "Alt+Print")]

    def test_bind_shortcut_defaults_to_the_remembered_shortcut(self, monkeypatch, tmp_path):
        monkeypatch.setattr(setup_desktop.hyprland, "is_hyprland_session", lambda: False)
        # No shortcut passed in -- bind_gnome_shortcut's own None default
        # (fall back to load_shortcut()) must reach it untouched.
        exec_path = tmp_path / "snipux"
        monkeypatch.setattr(setup_desktop, "find_console_script", lambda: exec_path)
        calls = []
        monkeypatch.setattr(
            setup_desktop.gnome,
            "bind_gnome_shortcut",
            lambda path, shortcut=None, **_kwargs: calls.append(shortcut) or "bound it",
        )

        linux.LinuxPlatform().bind_shortcut()

        assert calls == [None]

    def test_bind_shortcut_reports_plainly_when_the_console_script_cannot_be_found(
        self, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "find_console_script", lambda: None)

        result = linux.LinuxPlatform().bind_shortcut()

        assert "could not be found" in result
        assert "not re-bound" in result

    def test_unbind_shortcut_delegates_to_unbind_gnome_shortcut(self, monkeypatch):
        monkeypatch.setattr(setup_desktop.hyprland, "is_hyprland_session", lambda: False)
        monkeypatch.setattr(setup_desktop.gnome, "unbind_gnome_shortcut", lambda action: "removed it")

        assert linux.LinuxPlatform().unbind_shortcut() == "removed it"

    def test_default_save_folder_delegates_to_setup_desktop(self, monkeypatch, tmp_path):
        monkeypatch.setattr(setup_desktop, "default_save_folder", lambda: tmp_path)

        assert linux.LinuxPlatform().default_save_folder() == tmp_path

    def test_active_screen_uses_hyprlands_focused_output(self, monkeypatch):
        left = SimpleNamespace(name=lambda: "DP-2", geometry=lambda: QRect(0, 180, 1920, 1080))
        middle = SimpleNamespace(
            name=lambda: "HDMI-A-2", geometry=lambda: QRect(1920, 0, 2560, 1440)
        )
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        monkeypatch.setattr(QGuiApplication, "screens", lambda: [left, middle])
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(
                returncode=0,
                stdout='[{"name":"DP-2","focused":false},'
                '{"name":"HDMI-A-2","focused":true}]',
            ),
        )

        assert linux.LinuxPlatform().active_screen_geometry() == QRect(
            1920, 0, 2560, 1440
        )

    def test_active_screen_shares_one_hyprctl_query_within_a_snip(self, monkeypatch):
        screen = SimpleNamespace(name=lambda: "DP-2", geometry=lambda: QRect(0, 0, 1920, 1080))
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        monkeypatch.setattr(QGuiApplication, "screens", lambda: [screen])
        clock = [100.0]
        monkeypatch.setattr(time, "monotonic", lambda: clock[0])
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            return SimpleNamespace(
                returncode=0, stdout='[{"name":"DP-2","focused":true}]'
            )

        monkeypatch.setattr(subprocess, "run", run)
        platform_impl = linux.LinuxPlatform()

        # One overlay per screen all ask in the same instant: one spawn.
        for _ in range(5):
            assert platform_impl.active_screen_geometry() == QRect(0, 0, 1920, 1080)
        assert len(calls) == 1

        # The next snip must see where the pointer is now, not a stale answer.
        clock[0] += 5.0
        platform_impl.active_screen_geometry()
        assert len(calls) == 2

    def test_active_screen_does_not_query_hyprctl_off_hyprland(self, monkeypatch):
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: False)
        monkeypatch.setattr(
            subprocess, "run", Mock(side_effect=AssertionError("must not run"))
        )

        assert linux.LinuxPlatform().active_screen_geometry() is None

    def test_active_screen_degrades_when_hyprctl_fails(self, monkeypatch):
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout=""),
        )

        assert linux.LinuxPlatform().active_screen_geometry() is None

    def test_recording_controls_use_hyprlands_typed_dispatchers(self, monkeypatch):
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        monkeypatch.setattr(os, "getpid", lambda: 1234)
        calls = []

        def run(argv, **kwargs):
            calls.append((argv, kwargs))
            if argv[1:3] == ["clients", "-j"]:
                return SimpleNamespace(
                    returncode=0,
                    stdout=(
                        '[{"address":"0xabc","pid":1234,"floating":true,'
                        '"size":[420,52],"title":""}]'
                    ),
                )
            return SimpleNamespace(returncode=0, stdout="ok\n")

        monkeypatch.setattr(subprocess, "run", run)
        widget = SimpleNamespace(
            windowTitle=lambda: "snipux-recording-controls",
            width=lambda: 420,
            height=lambda: 52,
        )

        placed = linux.LinuxPlatform().place_recording_controls(
            widget, QPoint(2120, 36), QSize(420, 52)
        )

        assert placed is True
        assert calls[0][0] == ["hyprctl", "clients", "-j"]
        argv, kwargs = calls[1]
        assert argv[:2] == ["hyprctl", "eval"]
        assert "hl.dsp.window.set_prop" in argv[2]
        assert "prop='no_anim'" in argv[2]
        assert "prop='no_blur'" in argv[2]
        assert "prop='no_shadow'" in argv[2]
        assert "prop='decorate'" in argv[2]
        assert "prop='rounding'" in argv[2]
        assert "prop='dim_around'" not in argv[2]
        # Idempotent, because this runs on every tick of a recording: any
        # action Hyprland does not know ('set' included) is a toggle.
        assert "hl.dsp.window.float({action='on'" in argv[2]
        assert "hl.dsp.window.pin({action='on'" in argv[2]
        assert "hl.dsp.window.resize" in argv[2]
        assert "x=420, y=52" in argv[2]
        assert "x=2120, y=36" in argv[2]
        assert "address:0xabc" in argv[2]
        assert kwargs["timeout"] == 2

    def test_recording_control_placement_degrades_when_hyprctl_fails(
        self, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        monkeypatch.setattr(
            subprocess,
            "run",
            Mock(side_effect=subprocess.TimeoutExpired("hyprctl", 2)),
        )
        widget = SimpleNamespace(
            windowTitle=lambda: "snipux-recording-controls",
            width=lambda: 420,
            height=lambda: 52,
        )

        assert (
            linux.LinuxPlatform().place_recording_controls(
                widget, QPoint(10, 20), QSize(420, 52)
            )
            is False
        )

    def test_recording_controls_wait_for_the_tool_window_to_map(self, monkeypatch):
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        monkeypatch.setattr(os, "getpid", lambda: 44)
        sleeps = []
        replies = iter(
            [
                SimpleNamespace(returncode=0, stdout="[]"),
                SimpleNamespace(
                    returncode=0,
                    stdout=(
                        '[{"address":"0x44","pid":44,"floating":true,'
                        '"size":[300,42]}]'
                    ),
                ),
                SimpleNamespace(returncode=0, stdout="ok\n"),
            ]
        )
        monkeypatch.setattr(subprocess, "run", lambda *a, **k: next(replies))
        monkeypatch.setattr(time, "sleep", sleeps.append)
        widget = SimpleNamespace(windowTitle=lambda: "ignored-on-wayland")

        assert linux.LinuxPlatform().place_recording_controls(
            widget, QPoint(9, 10), QSize(300, 42)
        )
        assert sleeps == [0.025]

    def test_recording_controls_follow_their_title_after_their_size_changes(
        self, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        monkeypatch.setattr(os, "getpid", lambda: 44)
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            if argv[1:3] == ["clients", "-j"]:
                return SimpleNamespace(
                    returncode=0,
                    stdout=json.dumps([
                        {
                            "address": "0xdone",
                            "pid": 44,
                            "floating": True,
                            "size": [420, 52],
                            "title": "snipux-recording-controls-DP-1",
                            "initialTitle": "snipux-recording-controls-DP-1",
                        }
                    ]),
                )
            return SimpleNamespace(returncode=0, stdout="ok\n")

        monkeypatch.setattr(subprocess, "run", run)
        widget = SimpleNamespace(
            windowTitle=lambda: "snipux-recording-controls-DP-1"
        )

        assert linux.LinuxPlatform().place_recording_controls(
            widget, QPoint(810, 38), QSize(240, 42)
        )
        code = calls[1][2]
        assert "address:0xdone" in code
        assert "x=810, y=38" in code
        assert "x=240, y=42" in code

    def test_unmapped_recording_controls_get_their_rule_before_show(
        self, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        screen = SimpleNamespace(
            name=lambda: "HDMI-A-2",
            geometry=lambda: QRect(1920, 0, 2560, 1440),
        )
        monkeypatch.setattr(QGuiApplication, "screenAt", lambda point: screen)
        calls = []
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda argv, **kwargs: calls.append((argv, kwargs))
            or SimpleNamespace(returncode=0, stdout="[]"),
        )

        class Controls:
            flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint

            def isVisible(self):
                return False

            def windowFlags(self):
                return self.flags

            def setWindowFlags(self, flags):
                self.flags = flags

            def setWindowTitle(self, title):
                self.title = title

        widget = Controls()

        assert linux.LinuxPlatform().place_recording_controls(
            widget, QPoint(2120, 36), QSize(420, 52)
        )
        code = calls[0][0][2]
        assert "hl.window_rule" in code
        assert "float = true" in code
        assert "pin = true" in code
        assert "no_initial_focus = true" in code
        # Or Omarchy's floating workspaces give the outline a title bar.
        assert "decorate = false" in code
        assert 'monitor = "HDMI-A-2 silent"' in code
        assert "move = { 200, 36 }" in code
        assert "size = { 420, 52 }" in code
        assert Qt.WindowType.Tool not in widget.flags
        assert Qt.WindowType.Window in widget.flags
        assert widget.title.startswith("snipux-recording-controls-")

    def test_recording_frame_is_floated_before_each_edge_maps(self, monkeypatch):
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        screen = SimpleNamespace(
            name=lambda: "DP-1",
            geometry=lambda: QRect(0, 0, 1920, 1080),
        )
        monkeypatch.setattr(QGuiApplication, "screenAt", lambda point: screen)
        calls = []
        mapped = []

        class Edge:
            def __init__(self, rect):
                self._rect = rect

            def pos(self):
                return self._rect.topLeft()

            def size(self):
                return self._rect.size()

            def show(self):
                mapped.append(len(mapped) + 1)

            def windowFlags(self):
                return Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint

            def setWindowFlags(self, flags):
                self.flags = flags

            def setWindowTitle(self, title):
                self.title = title

        def run(argv, **kwargs):
            calls.append(argv)
            return SimpleNamespace(returncode=0, stdout="ok\n")

        monkeypatch.setattr(subprocess, "run", run)
        edges = [Edge(QRect(97, 197, 206, 3)), Edge(QRect(97, 350, 206, 3))]

        assert linux.LinuxPlatform().show_recording_frame(edges) is True

        evaluations = [
            argv[2]
            for argv in calls
            if argv[1] == "eval" and "hl.window_rule" in argv[2]
        ]
        assert len(evaluations) == 2
        assert mapped == [1, 2]
        assert all("no_anim = true" in code for code in evaluations)
        assert all("float = true" in code for code in evaluations)
        assert all("monitor = \"DP-1 silent\"" in code for code in evaluations)
        assert "move = { 97, 197 }" in evaluations[0]
        assert "size = { 206, 3 }" in evaluations[0]
        assert "move = { 97, 350 }" in evaluations[1]
        # One rule per edge, whatever region is being recorded: each edge
        # replaces the rule the last recording left for it, and anything a
        # build that named rules after their geometry left is switched off.
        assert "_G.snipux_recording_v2_frame_0 = hl.window_rule" in evaluations[0]
        assert "_G.snipux_recording_v2_frame_1 = hl.window_rule" in evaluations[1]
        for code in evaluations:
            assert "k:find('^snipux_recording_rule_')" in code
            assert "set_enabled(false)" in code
            assert "enabled = true" in code
        assert "197" not in evaluations[0].split("hl.window_rule")[0]

    def test_recording_frame_degrades_when_the_static_rule_fails(
        self, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        screen = SimpleNamespace(
            name=lambda: "DP-1",
            geometry=lambda: QRect(0, 0, 1920, 1080),
        )
        monkeypatch.setattr(QGuiApplication, "screenAt", lambda point: screen)
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: SimpleNamespace(returncode=1),
        )
        edge = SimpleNamespace(
            pos=lambda: QPoint(10, 20),
            size=lambda: QSize(100, 3),
            show=lambda: None,
        )

        assert linux.LinuxPlatform().show_recording_frame([edge]) is False

    def test_build_recording_registry_delegates_to_recording(self, monkeypatch):
        sentinel = object()
        monkeypatch.setattr(recording, "build_linux_registry", lambda: sentinel)

        assert linux.LinuxPlatform().build_recording_registry() is sentinel

    def test_ensure_stable_install_is_a_noop_by_default(self):
        # SNX-103: only WindowsPlatform overrides this -- a Linux install
        # (a source checkout, or pip/pipx, neither of which sets
        # `sys.frozen`) is already in a location a package manager
        # manages, so `Platform`'s base implementation is what runs here.
        assert linux.LinuxPlatform().ensure_stable_install() is None

    def test_relaunch_without_console_is_false_off_windows(self):
        # #52: only Windows runs snipux inside a console whose closing ends
        # it. Everywhere else a bare `snipux` becomes the tray app in place.
        assert linux.LinuxPlatform().relaunch_without_console() is False
        assert darwin.DarwinPlatform().relaunch_without_console() is False


class TestLinuxNotifications:
    """What a resident with no tray icon reports through."""

    class _Connection:
        def __init__(self, sent):
            self._sent = sent

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def send_and_get_reply(self, message, timeout=None):
            self._sent.append((message, timeout))

    def test_it_asks_the_notification_server(self, monkeypatch):
        pytest.importorskip("jeepney")
        sent = []
        monkeypatch.setattr(
            dbus, "open_dbus_connection", lambda: self._Connection(sent)
        )

        notifications._send_notification("Snip failed", "could not read a<b>.png")

        (message, timeout), = sent
        assert message.body[0] == "Snipux"
        assert message.body[3:5] == ("Snip failed", "could not read a&lt;b&gt;.png")
        assert timeout and timeout <= 5

    def test_a_bus_that_fails_is_logged_and_never_raised(self, monkeypatch):
        noted = []
        monkeypatch.setattr(log, "note", noted.append)

        def refuse():
            raise OSError("no bus")

        monkeypatch.setattr(dbus, "open_dbus_connection", refuse)

        notifications._send_notification("Snip failed", "why")

        assert len(noted) == 1 and "Snip failed: why" in noted[0]

    def test_it_is_sent_off_the_calling_thread(self, monkeypatch):
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/nowhere")
        started = threading.Event()
        threads = []

        def send(title, message):
            threads.append(threading.current_thread())
            started.set()

        monkeypatch.setattr(notifications, "_send_notification", send)

        assert REAL_LINUX_NOTIFY(linux.LinuxPlatform(), "Snipux", "hello") is True
        assert started.wait(5)
        assert threads != [threading.main_thread()]

    def test_with_no_session_bus_there_is_nothing_to_hand_it_to(self, monkeypatch):
        monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)

        assert REAL_LINUX_NOTIFY(linux.LinuxPlatform(), "Snipux", "hello") is False


class TestLinuxCertificates:
    def test_the_first_list_there_is(self, tmp_path, monkeypatch):
        there = tmp_path / "tls-ca-bundle.pem"
        there.touch()
        monkeypatch.setattr(
            linux.certificates, "_BUNDLES", (str(tmp_path / "missing"), str(there))
        )

        assert linux.certificates.bundle() == there

    def test_none_where_there_is_none(self, tmp_path, monkeypatch):
        monkeypatch.setattr(linux.certificates, "_BUNDLES", (str(tmp_path / "missing"),))

        assert linux.certificates.bundle() is None


class TestLinuxUpdatesAnAppImage:
    """What `LinuxPlatform` answers the update seam with. The file work is
    tested in test_linux_appimage.py; this is only the routing.
    """

    @pytest.fixture
    def appimage(self, monkeypatch, tmp_path):
        path = tmp_path / "Snipux.AppImage"
        path.write_bytes(b"running")
        monkeypatch.setenv("APPIMAGE", str(path))
        monkeypatch.setattr(linux_appimage, "_machine", lambda: "x86_64")
        return path

    def test_an_appimage_updates_from_the_releases_appimage(self, appimage):
        assert (
            linux.LinuxPlatform().update_asset_name("1.5.0")
            == "Snipux-1.5.0-x86_64.AppImage"
        )

    def test_anything_else_does_not_update_itself(self, monkeypatch):
        # pip, pipx and the .deb: each has a command of its own.
        monkeypatch.delenv("APPIMAGE", raising=False)
        platform = linux.LinuxPlatform()

        assert platform.update_asset_name("1.5.0") is None
        assert platform.install_update(pathlib.Path("x.AppImage")) is False
        assert platform.relaunch_after_update() is None

    def test_an_appimage_it_cannot_replace_does_not_offer_to(self, appimage, monkeypatch):
        # /opt/snipux, from the AUR package: root's to update, not ours.
        monkeypatch.setattr(linux_appimage, "can_replace", lambda path: False)

        assert linux.LinuxPlatform().update_asset_name("1.5.0") is None

    def test_installing_keeps_this_version_as_the_backup(self, appimage, monkeypatch):
        calls = []
        monkeypatch.setattr(
            linux_appimage, "install",
            lambda downloaded, target, version: calls.append((downloaded, target, version)),
        )
        downloaded = pathlib.Path("new.AppImage")

        assert linux.LinuxPlatform().install_update(downloaded) is True
        assert calls == [(downloaded, appimage.resolve(), __version__)]

    def test_restarting_starts_the_same_path(self, appimage, monkeypatch):
        started = []
        monkeypatch.setattr(
            linux_appimage, "relaunch", lambda path: started.append(path) or True
        )

        assert linux.LinuxPlatform().relaunch_after_update() is True
        assert started == [appimage.resolve()]

    def test_the_base_platform_leaves_restarting_to_the_installer(self, monkeypatch):
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        assert Platform.relaunch_after_update(object()) is None

    def test_but_starts_what_pip_just_upgraded(self, monkeypatch):
        # Nothing else will: pip writes the new version and walks away.
        monkeypatch.setattr(sys, "frozen", False, raising=False)
        monkeypatch.setattr(package, "is_source_checkout", lambda: False)
        monkeypatch.setattr(package, "relaunch", lambda: True)
        monkeypatch.delenv("APPIMAGE", raising=False)

        assert Platform.relaunch_after_update(object()) is True
        assert linux.LinuxPlatform().relaunch_after_update() is True

    def test_the_base_hint_is_the_command_or_the_page(self, monkeypatch):
        monkeypatch.setattr(sys, "frozen", False, raising=False)
        monkeypatch.setattr(package, "is_source_checkout", lambda: False)
        assert "snipux --update" in Platform.manual_update_hint(object(), "1.5.0")
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        assert "Releases page" in Platform.manual_update_hint(object(), "1.5.0")
