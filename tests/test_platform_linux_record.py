"""`LinuxPlatform` and the record shortcut."""

from pathlib import Path

import pytest

from snipux import setup_desktop
from snipux.platform import linux


class TestLinuxRecordShortcut:
    """`LinuxPlatform` hands the record shortcut to `setup_desktop` with
    its own action, so it lands in its own Hyprland block or GNOME slot.
    """

    def test_bind_delegates_with_the_record_action(self, monkeypatch):
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda: Path("/opt/snipux/bin/snipux")
        )
        calls = []
        monkeypatch.setattr(
            setup_desktop,
            "bind_linux_shortcut",
            lambda exec_path, shortcut=None, **kwargs: calls.append(
                (exec_path, shortcut, kwargs)
            ) or "bound",
        )

        assert linux.LinuxPlatform().bind_record_shortcut("Control+Alt+V") == "bound"
        assert calls == [
            (Path("/opt/snipux/bin/snipux"), "Control+Alt+V", {"action": setup_desktop.RECORD})
        ]

    def test_bind_with_no_shortcut_leaves_the_remembered_one_to_be_looked_up(self, monkeypatch):
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda: Path("/opt/snipux/bin/snipux")
        )
        calls = []
        monkeypatch.setattr(
            setup_desktop,
            "bind_linux_shortcut",
            lambda exec_path, shortcut=None, **kwargs: calls.append(shortcut) or "bound",
        )

        linux.LinuxPlatform().bind_record_shortcut()

        assert calls == [None]

    def test_bind_says_so_when_snipux_cannot_find_itself(self, monkeypatch):
        monkeypatch.setattr(setup_desktop, "find_console_script", lambda: None)
        monkeypatch.setattr(
            setup_desktop,
            "bind_linux_shortcut",
            lambda *args, **kwargs: pytest.fail("bound with nothing to run"),
        )

        message = linux.LinuxPlatform().bind_record_shortcut()

        assert "record shortcut was not re-bound" in message

    def test_unbind_delegates_with_the_record_action(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            setup_desktop,
            "unbind_linux_shortcut",
            lambda **kwargs: calls.append(kwargs) or "unbound",
        )

        assert linux.LinuxPlatform().unbind_record_shortcut() == "unbound"
        assert calls == [{"action": setup_desktop.RECORD}]

    def test_the_snip_shortcut_is_still_bound_the_way_it_was(self, monkeypatch):
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda: Path("/opt/snipux/bin/snipux")
        )
        calls = []
        monkeypatch.setattr(
            setup_desktop,
            "bind_linux_shortcut",
            lambda *args, **kwargs: calls.append((args, kwargs)) or "bound",
        )

        linux.LinuxPlatform().bind_shortcut("Alt+Print")

        [(args, kwargs)] = calls
        assert "action" not in kwargs

    def test_setup_passes_on_what_was_asked_for(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            setup_desktop, "run_setup", lambda **kwargs: calls.append(kwargs) or 0
        )

        linux.LinuxPlatform().install_desktop_integration()
        linux.LinuxPlatform().install_desktop_integration(record_shortcut="off")

        assert [call["record_shortcut"] for call in calls] == [None, "off"]

    @pytest.mark.parametrize(
        "report, problem",
        [
            (None, None),
            ("Bound Control+Alt+R to run: snipux --record", None),
            ("Control+Alt+R is already bound in /h/x.", "Control+Alt+R is already bound in /h/x."),
        ],
    )
    def test_setup_says_whether_it_was_bound(self, monkeypatch, report, problem):
        monkeypatch.setattr(
            setup_desktop, "run_setup", lambda on_bound, **_: on_bound("Bound it", report, None) or 0
        )
        current = linux.LinuxPlatform()

        current.install_desktop_integration()

        assert current.record_shortcut_problem == problem
        assert current.shortcut_problem is None

    def test_whether_it_is_held_is_asked_of_the_desktop(self, monkeypatch):
        asked = []
        monkeypatch.setattr(
            setup_desktop, "linux_shortcut_is_set", lambda action: asked.append(action) or True
        )

        assert linux.LinuxPlatform().holds_record_shortcut()
        assert asked == [setup_desktop.RECORD]
