"""The portable exe updating itself, as `WindowsPlatform` offers it. The
update itself is in test_windows_portable_update.py."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from snipux.platform import UpdateError, package, windows, windows_portable
from snipux.platform.windows import launcher, message_box, updates


@pytest.fixture
def portable(monkeypatch, tmp_path) -> Path:
    """This process, as the portable build running from its own folder."""
    monkeypatch.setenv("SNIPUX_INSTALL_DIR", str(tmp_path / "snipux"))
    exe = tmp_path / "snipux" / "snipux.exe"
    (exe.parent / "_internal").mkdir(parents=True)
    exe.write_bytes(b"exe")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    return exe


@pytest.fixture
def started(monkeypatch) -> list[Path]:
    started: list[Path] = []
    monkeypatch.setattr(windows_portable, "start_update", started.append)
    return started


class TestThePortableBuild:
    def test_it_updates_from_the_portable_exe(self, portable):
        assert windows.WindowsPlatform().update_asset_name("1.6.0") == "snipux.exe"

    def test_the_installers_build_in_that_folder_still_uses_the_installer(
        self, portable, monkeypatch
    ):
        (portable.parent / "unins000.exe").write_bytes(b"uninstaller")
        ran = []
        monkeypatch.setattr(updates, "install_update", lambda path: ran.append(path) or True)
        platform = windows.WindowsPlatform()

        assert platform.update_asset_name("1.6.0") == "snipux-setup-1.6.0.exe"
        assert platform.install_update(Path("setup.exe")) is True
        assert ran == [Path("setup.exe")]

    def test_nothing_is_started_until_snipux_is_ready_to_quit(self, portable, started):
        platform = windows.WindowsPlatform()

        assert platform.install_update(Path("snipux.exe")) is True
        assert started == []

        # None: the update starts the new version, not this process.
        assert platform.relaunch_after_update() is None
        assert started == [Path("snipux.exe")]

    def test_it_is_started_once(self, portable, started):
        platform = windows.WindowsPlatform()
        platform.install_update(Path("snipux.exe"))
        platform.relaunch_after_update()

        platform.relaunch_after_update()

        assert len(started) == 1

    def test_a_window_kept_open_means_it_was_not_installed(self, portable):
        platform = windows.WindowsPlatform()
        platform.install_update(Path("snipux.exe"))

        said = platform.update_kept_waiting("1.6.0")

        assert "was not installed" in said and "pick Update again" in said

    def test_every_other_build_says_what_it_always_did(self):
        said = windows.WindowsPlatform().update_kept_waiting("1.6.0")

        assert said == "Snipux 1.6.0 is installed. Quit Snipux and open it again to use it."

    def test_a_folder_that_became_unwritable_is_said_and_nothing_started(
        self, portable, started, monkeypatch
    ):
        def refuse(**kwargs):
            raise PermissionError("access is denied")

        monkeypatch.setattr("tempfile.TemporaryFile", refuse)
        platform = windows.WindowsPlatform()

        assert platform.update_asset_name("1.6.0") is None
        assert "cannot write" in platform.manual_update_hint("1.6.0")
        with pytest.raises(UpdateError, match="cannot write"):
            platform.install_update(Path("snipux.exe"))
        platform.relaunch_after_update()
        assert started == []

    def test_a_build_run_from_anywhere_else_says_the_releases_page(
        self, portable, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(sys, "executable", str(tmp_path / "Downloads" / "snipux.exe"))
        platform = windows.WindowsPlatform()

        assert platform.update_asset_name("1.6.0") is None
        assert "Releases page" in platform.manual_update_hint("1.6.0")


class TestComingUp:
    def test_the_install_confirms_the_update_that_put_it_there(self, portable):
        (portable.parent / ".replaced").mkdir()

        assert windows.WindowsPlatform().confirm_update() is True
        assert not (portable.parent / ".replaced").exists()

    def test_another_snipux_does_not_confirm_it(self, portable, monkeypatch, tmp_path):
        (portable.parent / ".replaced").mkdir()
        monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))

        assert windows.WindowsPlatform().confirm_update() is False
        assert (portable.parent / ".replaced").is_dir()


class TestFinishing:
    def test_the_downloaded_version_finishes_the_update_and_ends(
        self, portable, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(sys, "executable", str(tmp_path / "update" / "snipux.exe"))
        finished = []

        def finish(target, arguments, *, tell):
            finished.append((target, arguments, tell))
            return 0

        monkeypatch.setattr(windows_portable, "finish_update", finish)

        arguments = ["--finish-update"]
        assert windows.WindowsPlatform().hand_off_to_stable_install(arguments) == 0
        assert finished == [(portable, arguments, message_box.show)]

    def test_a_message_that_cannot_be_shown_is_not_an_error(self, monkeypatch):
        monkeypatch.delattr(message_box.ctypes, "windll", raising=False)

        message_box.show("It is in the log as well.")


class TestAPipInstall:
    """pip has upgraded it in place, and nothing else will start it."""

    @pytest.fixture(autouse=True)
    def _installed(self, monkeypatch, tmp_path):
        monkeypatch.setattr(sys, "frozen", False, raising=False)
        monkeypatch.setattr(package, "is_source_checkout", lambda: False)
        monkeypatch.setattr(sys, "prefix", str(tmp_path / "venv"))

    def test_it_starts_through_the_windowless_launcher(self, monkeypatch):
        started = []
        monkeypatch.setattr(launcher, "relaunch", lambda: started.append(1) or True)
        monkeypatch.setattr(package, "relaunch", lambda: pytest.fail("a console"))

        assert windows.WindowsPlatform().relaunch_after_update() is True
        assert started == [1]

    def test_without_one_it_starts_the_interpreter(self, monkeypatch):
        monkeypatch.setattr(launcher, "relaunch", lambda: False)
        monkeypatch.setattr(package, "relaunch", lambda: True)

        assert windows.WindowsPlatform().relaunch_after_update() is True

    def test_a_source_folder_is_not_started_again(self, monkeypatch):
        monkeypatch.setattr(package, "is_source_checkout", lambda: True)
        monkeypatch.setattr(launcher, "relaunch", lambda: pytest.fail("started"))

        assert windows.WindowsPlatform().relaunch_after_update() is None
