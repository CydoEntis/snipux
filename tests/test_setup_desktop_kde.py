"""Desktop integration on KDE Plasma: the shortcuts as actions KDE's shortcut
service reads, and the entry KWin's screenshot service looks for. The session
bus and `kbuildsycoca6` are faked; nothing reaches a real KDE."""

import sys
from pathlib import PurePosixPath
from unittest.mock import Mock

import jeepney
import pytest
from jeepney import HeaderFields

from snipux import dbus, setup_desktop
from snipux.setup_desktop import kde
from snipux.setup_desktop.actions import HISTORY, RECORD, SNIP, TEXT
from snipux.setup_desktop.kde import kglobalaccel, screenshot_entry, shortcut_entry, sycoca

# POSIX on every runner: these are paths on the Linux desktop the entry is for.
_LAUNCHER = PurePosixPath("/opt/snipux/snipux")


class _ShortcutService:
    """kglobalaccel on a faked session bus: records each call, and answers
    `globalShortcutsByKey` with whoever `holders` names."""

    def __init__(self, holders=()):
        self.calls = []
        self.holders = list(holders)

    def send_and_get_reply(self, message, timeout=None):
        member = message.header.fields[HeaderFields.member]
        self.calls.append((member, message.header.fields.get(HeaderFields.signature), message.body))
        reply = Mock()
        reply.header.message_type = jeepney.MessageType.method_return
        reply.body = (self.holders,) if member == "globalShortcutsByKey" else ([],)
        return reply

    def close(self):
        pass


@pytest.fixture
def plasma(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
    rebuilt = []
    monkeypatch.setattr(sycoca, "rebuild", lambda *a, **k: rebuilt.append(True) or True)
    service = _ShortcutService()
    monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus="SESSION", **_kw: service)
    monkeypatch.setattr(
        "snipux.setup_desktop.kde.shortcuts.find_console_script", lambda name="snipux": _LAUNCHER
    )
    return {"service": service, "rebuilt": rebuilt, "apps": tmp_path / "data" / "applications"}


def _entry(plasma) -> str:
    return (plasma["apps"] / shortcut_entry.ENTRY).read_text(encoding="utf-8")


class TestTheSession:
    @pytest.mark.parametrize("desktop", ["KDE", "kde", "ubuntu:KDE"])
    def test_plasma_names_itself_kde(self, monkeypatch, desktop):
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)

        assert kde.is_kde_session()

    def test_or_says_it_is_a_full_kde_session(self, monkeypatch):
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "")
        monkeypatch.setenv("KDE_FULL_SESSION", "true")

        assert kde.is_kde_session()

    def test_gnome_is_not(self, monkeypatch):
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")

        assert not kde.is_kde_session()


class TestKeys:
    def test_snipuxs_spelling_becomes_qts(self):
        assert kglobalaccel.qt_shortcut("Control+Alt+S") == "Ctrl+Alt+S"
        assert kglobalaccel.qt_shortcut("Super+Shift+Print") == "Shift+Meta+Print"

    def test_a_key_sequence_is_four_qt_key_codes(self):
        assert kglobalaccel.key_codes("Control+Alt+S") == [0x04000000 | 0x08000000 | 0x53, 0, 0, 0]
        assert kglobalaccel.key_codes("Print") == [0x01000009, 0, 0, 0]


class TestBinding:
    def test_the_shortcut_is_an_action_kde_reads(self, plasma):
        report = setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+S")

        assert setup_desktop.shortcut_problem(report) is None
        text = _entry(plasma)
        assert "NoDisplay=true" in text
        assert "Actions=snip;" in text
        assert "[Desktop Action snip]\nName=Snip\nExec=/opt/snipux/snipux --snip\n" in text
        assert "X-KDE-Shortcuts=Ctrl+Alt+S" in text
        assert plasma["rebuilt"]

    def test_no_gnome_advice_on_plasma(self, plasma):
        report = setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+S")

        assert "GNOME" not in report and "gsettings" not in report

    def test_kde_is_told_the_new_keys_of_a_shortcut_it_knows(self, plasma):
        setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+S")

        member, signature, body = plasma["service"].calls[-1]
        assert (member, signature) == ("setShortcutKeys", "asa(ai)u")
        assert body[0] == ["snipux-shortcuts.desktop", "snip", "Snipux", "Snip"]
        assert body[1] == [(kglobalaccel.key_codes("Control+Alt+S"),)]
        assert body[2] == 4

    def test_each_shortcut_keeps_the_others(self, plasma):
        setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+S")
        setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+R", action=RECORD)

        text = _entry(plasma)
        assert "Actions=snip;record;" in text
        assert "Exec=/opt/snipux/snipux --record" in text
        assert setup_desktop.linux_shortcut_is_set(SNIP)
        assert setup_desktop.linux_shortcut_is_set(RECORD)
        assert not setup_desktop.linux_shortcut_is_set(HISTORY)

    def test_an_entry_that_already_says_it_is_not_rewritten(self, plasma):
        setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+S")
        plasma["rebuilt"].clear()

        setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+S")

        assert plasma["rebuilt"] == []

    def test_an_optional_shortcut_takes_no_key_kde_has_given_away(self, plasma):
        plasma["service"].holders = [
            ("", "", "org.kde.spectacle.desktop", "Spectacle", "RectangularRegionScreenShot",
             "Capture Rectangular Region", [], []),
        ]

        report = setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+H", action=HISTORY)

        assert "Spectacle’s" in report or "Spectacle's" in report
        assert "Capture Rectangular Region" in report
        assert not setup_desktop.linux_shortcut_is_set(HISTORY)

    def test_snipuxs_own_keys_are_no_clash(self, plasma):
        plasma["service"].holders = [
            ("", "", shortcut_entry.ENTRY, "Snipux", "history", "Recents", [], []),
        ]

        assert kde.find_kde_conflict("Control+Alt+H") is None


class TestUnbinding:
    def test_one_goes_and_the_others_stay(self, plasma):
        setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+S")
        setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+C", action=TEXT)

        report = setup_desktop.unbind_linux_shortcut(action=TEXT)

        assert report.startswith("Removed")
        assert not setup_desktop.linux_shortcut_is_set(TEXT)
        assert setup_desktop.linux_shortcut_is_set(SNIP)
        member, _signature, body = plasma["service"].calls[-1]
        assert member == "setShortcutKeys" and body[1] == []

    def test_the_last_one_takes_the_entry_with_it(self, plasma):
        setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+C", action=TEXT)

        setup_desktop.unbind_linux_shortcut(action=TEXT)

        assert not (plasma["apps"] / shortcut_entry.ENTRY).exists()

    def test_nothing_bound_is_nothing_to_remove(self, plasma):
        report = setup_desktop.unbind_linux_shortcut(action=TEXT)

        assert "nothing to remove" in report


class TestTheScreenshotEntry:
    def test_from_pip_it_names_the_interpreter_and_runs_snipux(self):
        text = screenshot_entry.render(PurePosixPath("/usr/bin/python3.13"), frozen=False)

        assert "Exec=/usr/bin/python3.13 -m snipux --settings" in text
        assert "X-KDE-DBUS-Restricted-Interfaces=org.kde.KWin.ScreenShot2" in text
        assert "NoDisplay=true" in text
        # KDE reads Hidden=true as deleted, and KWin would not find it.
        assert "Hidden" not in text

    def test_a_frozen_build_names_itself(self):
        text = screenshot_entry.render(PurePosixPath("/opt/snipux/snipux"), frozen=True)

        assert "Exec=/opt/snipux/snipux --settings" in text

    @pytest.mark.skipif(sys.platform == "win32", reason="a symlink needs privileges there")
    def test_it_names_what_proc_says_this_process_is(self, tmp_path):
        real = tmp_path / "python3.13"
        real.write_text("")
        link = tmp_path / "exe"
        link.symlink_to(real)

        assert screenshot_entry.running_executable(str(link)) == real.resolve()

    def test_written_once_and_asked_again_only_when_it_changed(self, plasma):
        python = PurePosixPath("/usr/bin/python3.13")

        assert screenshot_entry.write(plasma["apps"], python) is True
        assert screenshot_entry.write(plasma["apps"], python) is False
        assert screenshot_entry.write(plasma["apps"], PurePosixPath("/tmp/.mount_x/snipux")) is True
        assert plasma["rebuilt"]


class TestSetupAndRemove:
    def test_setup_on_plasma_writes_both_entries(self, plasma, tmp_path):
        result = setup_desktop.run_setup(
            exec_path=_LAUNCHER,
            applications_dir=plasma["apps"],
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
            config_dir=tmp_path / "config",
        )

        assert result == 0
        assert (plasma["apps"] / screenshot_entry.ENTRY).exists()
        assert "X-KDE-Shortcuts=Ctrl+Alt+S" in _entry(plasma)

    def test_remove_takes_both_away(self, plasma, tmp_path):
        setup_desktop.bind_linux_shortcut(_LAUNCHER, "Control+Alt+S")
        screenshot_entry.write(plasma["apps"], PurePosixPath("/usr/bin/python3.13"))

        setup_desktop.run_remove(
            applications_dir=plasma["apps"],
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
            config_dir=tmp_path / "config",
        )

        assert not (plasma["apps"] / screenshot_entry.ENTRY).exists()
        assert not (plasma["apps"] / shortcut_entry.ENTRY).exists()

    def test_an_upgrade_binds_what_plasma_never_had(self, plasma, monkeypatch):
        monkeypatch.setattr(
            "snipux.setup_desktop.setup.find_console_script", lambda name="snipux": _LAUNCHER
        )

        setup_desktop.catch_up_kde()

        assert setup_desktop.linux_shortcut_is_set(SNIP)
        assert (plasma["apps"] / screenshot_entry.ENTRY).exists()

    def test_an_upgrade_elsewhere_does_nothing(self, monkeypatch, tmp_path):
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

        setup_desktop.catch_up_kde()

        assert not (tmp_path / "applications").exists()
