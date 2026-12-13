"""The portable exe replacing itself with a newer one
(`snipux/platform/windows_portable/update.py` and `finish.py`).

Both halves are faked the way test_windows_portable.py fakes a single-file
build, in temp folders: nothing is started, and a process that is running is
one that says so.
"""

from __future__ import annotations

import errno
import sys
from pathlib import Path

import pytest

from snipux import __version__, log
from snipux.platform import UpdateError, windows_portable
from snipux.platform.windows_portable import finish, install, process, update


class _Process:
    """A started process: None from `poll` while it runs."""

    def __init__(self, code=None):
        self.code = code

    def poll(self):
        return self.code


class _Machine:
    """An install folder holding the old folder build, and a downloaded
    single file this process is."""

    def __init__(self, monkeypatch, tmp_path: Path):
        self.root = tmp_path / "Local" / "snipux"
        self.target = self.root / "snipux.exe"
        self.libraries = self.root / "_internal"
        self.libraries.mkdir(parents=True)
        self.target.write_bytes(b"old-exe")
        (self.libraries / "old.dll").write_bytes(b"old")

        self.bundle = tmp_path / "Temp" / "_MEI1"
        folder_exe = self.bundle / windows_portable.FOLDER_EXE
        folder_exe.parent.mkdir(parents=True)
        folder_exe.write_bytes(b"new-exe")
        (self.bundle / "new.dll").write_bytes(b"new")
        self.download = tmp_path / "Temp" / "snipux-update-x" / "snipux.exe"
        self.download.parent.mkdir()
        self.download.write_bytes(b"new-single-file")
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "_MEIPASS", str(self.bundle), raising=False)
        monkeypatch.setattr(sys, "executable", str(self.download))

        self.started: list[bytes] = []
        self.told: list[str] = []
        self.slept = 0
        self.trial_passes = True
        # How many looks it takes for the old version to be gone.
        self.still_running_for = 0
        # What each build does when it is started: an exit code, None to stay
        # up, or "comes up" to say it has.
        self.behaves = {b"old-exe": None, b"new-exe": "comes up"}
        monkeypatch.setattr(install, "_starts", lambda exe: self.trial_passes)
        monkeypatch.setattr(install, "in_use", self._in_use)
        monkeypatch.setattr(finish, "in_use", self._in_use)
        monkeypatch.setattr(process.subprocess, "Popen", self._popen)

    def _in_use(self, _exe):
        self.still_running_for -= 1
        return self.still_running_for >= 0

    def _popen(self, command, **_kwargs):
        exe = Path(command[0])
        assert exe == self.target
        build = exe.read_bytes()
        self.started.append(build)
        behaves = self.behaves.get(build)
        if isinstance(behaves, OSError):
            raise behaves
        if behaves == "comes up":
            windows_portable.confirm(self.target)
            return _Process()
        return _Process(behaves)

    def _sleep(self, seconds):
        self.slept += seconds

    def finish(self, *more: str) -> int:
        return windows_portable.finish_update(
            self.target, [update.FINISH_FLAG, *more],
            tell=self.told.append, sleep=self._sleep,
        )

    def names(self) -> set[str]:
        return {entry.name for entry in self.root.iterdir()}

    def assert_old_is_back(self):
        assert self.target.read_bytes() == b"old-exe"
        assert (self.libraries / "old.dll").is_file()
        assert not (self.libraries / "new.dll").exists()
        assert self.names() == {"snipux.exe", "_internal"}
        assert self.started[-1:] == [b"old-exe"], "the old version runs again"

    def assert_new_is_in(self):
        assert self.target.read_bytes() == b"new-exe"
        assert (self.libraries / "new.dll").is_file()
        assert not (self.libraries / "old.dll").exists()


@pytest.fixture
def machine(monkeypatch, tmp_path):
    return _Machine(monkeypatch, tmp_path)


class TestFinishing:
    def test_it_replaces_the_old_version_and_starts_the_new_one(self, machine):
        assert machine.finish() == 0

        machine.assert_new_is_in()
        assert machine.started == [b"new-exe"]
        assert machine.told == []
        assert machine.names() == {"snipux.exe", "_internal"}

    def test_it_says_it_is_running_before_anything_else(self, machine, monkeypatch):
        seen = []
        monkeypatch.setattr(
            finish, "in_use",
            lambda exe: seen.append((machine.download.parent / "started").exists()),
        )

        machine.finish()

        assert seen[0] is True

    def test_it_waits_for_the_old_version_to_be_gone(self, machine):
        machine.still_running_for = 5

        assert machine.finish() == 0

        assert machine.slept == pytest.approx(5 * finish._POLL_S)
        machine.assert_new_is_in()

    def test_an_old_version_that_stays_is_left_running_and_not_doubled(self, machine):
        machine.still_running_for = 10_000

        assert machine.finish() == 1

        # Starting it again would find itself running and ask it for a snip.
        assert machine.started == []
        assert machine.target.read_bytes() == b"old-exe"
        assert "still running" in machine.told[0] and __version__ in machine.told[0]
        assert machine.slept <= finish._QUIT_TIMEOUT_S

    def test_one_called_off_does_nothing_and_says_nothing(self, machine):
        (machine.download.parent / "cancelled").touch()

        assert machine.finish() == 1

        assert machine.started == [] and machine.told == []
        assert machine.target.read_bytes() == b"old-exe"

    def test_one_called_off_while_it_waits_stops_waiting(self, machine):
        machine.still_running_for = 10_000

        def called_off(_seconds):
            (machine.download.parent / "cancelled").touch()

        assert windows_portable.finish_update(
            machine.target, [update.FINISH_FLAG],
            tell=machine.told.append, sleep=called_off,
        ) == 1
        assert machine.told == []

    def test_the_old_version_is_kept_until_the_new_one_has_come_up(self, machine):
        kept = []
        machine.behaves[b"new-exe"] = None   # slow: running, not yet up
        real_sleep = machine._sleep

        def sleep(seconds):
            real_sleep(seconds)
            kept.append((machine.root / ".replaced" / "snipux.exe").read_bytes())

        machine._sleep = sleep

        assert machine.finish() == 0

        assert set(kept) == {b"old-exe"}
        machine.assert_new_is_in()
        assert (machine.root / ".replaced" / "_internal" / "old.dll").is_file()
        assert machine.told == []


class TestAnInstallThatFails:
    def test_a_copy_that_does_not_start_is_not_installed(self, machine):
        machine.trial_passes = False

        assert machine.finish() == 1

        machine.assert_old_is_back()
        assert "did not start" in machine.told[0]
        assert "You still have the version you had" in machine.told[0]

    def test_a_full_disk_says_so(self, machine, monkeypatch):
        def full(*args, **kwargs):
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(install.shutil, "copytree", full)

        assert machine.finish() == 1

        machine.assert_old_is_back()
        assert "not enough free space" in machine.told[0]

    def test_a_move_that_is_refused_is_undone(self, machine, monkeypatch):
        def refuse(source, destination):
            raise PermissionError("access is denied")

        monkeypatch.setattr(install.os, "replace", refuse)

        assert machine.finish() == 1

        machine.assert_old_is_back()

    def test_it_is_kept_in_the_log(self, machine):
        machine.trial_passes = False

        machine.finish()

        assert machine.told[0] in log.notes_path().read_text(encoding="utf-8")

    def test_a_snipux_started_meanwhile_is_left_alone(self, machine, monkeypatch):
        # Gone when the updater looked, opened again before it could install.
        monkeypatch.setattr(install, "in_use", lambda exe: True)
        answers = iter([False, True])
        monkeypatch.setattr(finish, "in_use", lambda exe: next(answers))

        assert machine.finish() == 1

        assert machine.started == []
        assert machine.target.read_bytes() == b"old-exe"
        assert "is running from" in machine.told[0]

    def test_an_install_that_became_the_installers_is_not_touched(self, machine):
        (machine.root / "unins000.exe").write_bytes(b"uninstaller")

        assert machine.finish() == 1

        assert machine.target.read_bytes() == b"old-exe"
        assert machine.started == [b"old-exe"]
        assert "installer" in machine.told[0]

    def test_a_download_that_carries_no_folder_build_is_refused(
        self, machine, monkeypatch
    ):
        monkeypatch.setattr(sys, "_MEIPASS", str(machine.root), raising=False)

        assert machine.finish() == 1

        machine.assert_old_is_back()
        assert "not a portable Snipux" in machine.told[0]

    def test_an_old_version_that_will_not_start_again_says_what_to_do(self, machine):
        machine.trial_passes = False
        machine.behaves[b"old-exe"] = OSError("blocked")

        assert machine.finish() == 1

        assert "could not be started again" in machine.told[0]
        assert "Releases page" in machine.told[0]


class TestANewVersionThatDoesNotComeUp:
    def test_one_that_crashes_has_the_old_one_put_back(self, machine):
        machine.behaves[b"new-exe"] = 1

        assert machine.finish() == 1

        assert machine.started == [b"new-exe", b"old-exe"]
        machine.assert_old_is_back()
        assert "did not start" in machine.told[0]

    def test_one_windows_will_not_start_has_the_old_one_put_back(self, machine):
        machine.behaves[b"new-exe"] = OSError("blocked")

        assert machine.finish() == 1

        machine.assert_old_is_back()

    def test_one_that_leaves_by_itself_is_not_a_crash(self, machine):
        # Another Snipux answered, so it handed over and ended.
        machine.behaves[b"new-exe"] = 0

        assert machine.finish() == 0

        machine.assert_new_is_in()
        assert machine.told == []

    def test_an_old_one_that_cannot_be_put_back_says_what_to_do(
        self, machine, monkeypatch
    ):
        machine.behaves[b"new-exe"] = 1
        real_rename = install.os.rename

        def refuse(source, destination):
            if Path(source).name == ".replaced":
                raise PermissionError("access is denied")
            real_rename(source, destination)

        monkeypatch.setattr(install.os, "rename", refuse)

        assert machine.finish() == 1

        assert "could not be put back" in machine.told[0]
        assert "Releases page" in machine.told[0]
        # Still there to be found.
        assert (machine.root / ".replaced" / "snipux.exe").read_bytes() == b"old-exe"

    def test_putting_it_back_that_fails_half_way_leaves_both_whole(
        self, machine, monkeypatch
    ):
        machine.behaves[b"new-exe"] = 1
        real_replace = install.os.replace
        calls = []

        def refuse_the_second(source, destination):
            calls.append(source)
            if len(calls) > 1:
                raise PermissionError("access is denied")
            real_replace(source, destination)

        monkeypatch.setattr(install.os, "replace", refuse_the_second)

        assert machine.finish() == 1

        machine.assert_new_is_in()
        kept = machine.root / ".replaced"
        assert (kept / "snipux.exe").read_bytes() == b"old-exe"
        assert (kept / "_internal" / "old.dll").is_file()


class TestAMachineThatOnlyRunsTheSingleFile:
    @pytest.fixture
    def single(self, machine):
        machine.target.write_bytes(b"old-single-file")
        (machine.libraries / "old.dll").unlink()
        machine.libraries.rmdir()
        machine.behaves.update({b"old-single-file": None, b"new-single-file": "comes up"})
        machine.trial_passes = False
        return machine

    def test_the_single_file_is_replaced_by_the_new_one(self, single):
        assert single.finish(update.SINGLE_FILE) == 0

        assert single.target.read_bytes() == b"new-single-file"
        assert single.started == [b"new-single-file"]
        assert single.names() == {"snipux.exe"}

    def test_a_folder_build_is_used_if_it_starts_now(self, single):
        single.trial_passes = True

        assert single.finish(update.SINGLE_FILE) == 0

        single.assert_new_is_in()

    def test_one_that_crashes_has_the_old_file_put_back(self, single):
        single.behaves[b"new-single-file"] = 1

        assert single.finish(update.SINGLE_FILE) == 1

        assert single.target.read_bytes() == b"old-single-file"
        assert single.started[-1] == b"old-single-file"
        assert single.names() == {"snipux.exe"}

    def test_libraries_of_an_older_build_are_moved_out_of_its_way(self, single):
        single.libraries.mkdir()
        (single.libraries / "stale.dll").write_bytes(b"x")

        single.finish(update.SINGLE_FILE)

        assert not single.libraries.exists()

    def test_a_folder_install_never_becomes_a_single_file(self, single):
        assert single.finish() == 1

        assert single.target.read_bytes() == b"old-single-file"


class TestWhichLaunchFinishesAnUpdate:
    def test_the_downloaded_one(self, machine):
        assert windows_portable.is_update(machine.target, [update.FINISH_FLAG])

    def test_not_an_ordinary_launch(self, machine):
        assert not windows_portable.is_update(machine.target, ["--snip"])

    def test_not_the_install_itself(self, machine, monkeypatch):
        monkeypatch.setattr(sys, "executable", str(machine.target))

        assert not windows_portable.is_update(machine.target, [update.FINISH_FLAG])

    def test_not_a_pip_install(self, machine, monkeypatch):
        monkeypatch.setattr(sys, "frozen", False, raising=False)

        assert not windows_portable.is_update(machine.target, [update.FINISH_FLAG])


class TestWhichBuildsCanUpdate:
    @pytest.fixture
    def running(self, machine, monkeypatch):
        """The old version, running from its folder."""
        monkeypatch.setattr(sys, "executable", str(machine.target))
        monkeypatch.setattr(sys, "_MEIPASS", str(machine.libraries), raising=False)
        return machine

    def test_the_portable_install_can(self, running):
        assert windows_portable.can_update(running.target)
        assert running.names() == {"snipux.exe", "_internal"}, "trying it left a file"

    def test_the_installers_cannot(self, running):
        (running.root / "unins000.exe").write_bytes(b"uninstaller")

        assert not windows_portable.can_update(running.target)

    def test_a_build_run_from_somewhere_else_cannot(self, running, monkeypatch):
        monkeypatch.setattr(sys, "executable", str(running.download))

        assert not windows_portable.can_update(running.target)

    def test_a_pip_install_cannot(self, running, monkeypatch):
        monkeypatch.setattr(sys, "frozen", False, raising=False)

        assert not windows_portable.can_update(running.target)

    def test_a_folder_that_cannot_be_written_is_said(self, running, monkeypatch):
        def refuse(**kwargs):
            raise PermissionError("access is denied")

        monkeypatch.setattr(update.tempfile, "TemporaryFile", refuse)

        assert not windows_portable.can_update(running.target)
        assert str(running.root) in windows_portable.manual_hint(running.target)
        assert "cannot write" in windows_portable.manual_hint(running.target)


class TestStartingTheUpdater:
    @pytest.fixture
    def running(self, machine, monkeypatch):
        monkeypatch.setattr(sys, "executable", str(machine.target))
        monkeypatch.setattr(sys, "_MEIPASS", str(machine.libraries), raising=False)
        commands = []

        def start(outcome, marks=True):
            def popen(command, **kwargs):
                commands.append((command, kwargs))
                if isinstance(outcome, OSError):
                    raise outcome
                if marks:
                    (machine.download.parent / "started").touch()
                return outcome

            monkeypatch.setattr(process.subprocess, "Popen", popen)
            return commands

        machine.start = start
        return machine

    def _update(self, machine):
        windows_portable.start_update(machine.download, sleep=machine._sleep)

    def test_the_download_is_started_on_its_own(self, running):
        commands = running.start(_Process())

        self._update(running)

        command, kwargs = commands[0]
        assert command == [str(running.download), "--finish-update"]
        # Not in the folder that is about to be replaced.
        assert kwargs["cwd"] == str(running.download.parent)
        assert kwargs["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"

    def test_a_single_file_says_that_is_what_it_is(self, running, monkeypatch):
        commands = running.start(_Process())
        monkeypatch.setattr(sys, "_MEIPASS", str(running.bundle), raising=False)

        self._update(running)

        assert commands[0][0][1:] == ["--finish-update", "single-file"]

    def test_one_windows_refuses_to_start_is_said(self, running):
        running.start(OSError(errno.EACCES, "Blocked by policy"))

        with pytest.raises(UpdateError, match="nothing was changed"):
            self._update(running)

    def test_one_that_ends_at_once_is_said(self, running):
        running.start(_Process(code=1), marks=False)

        with pytest.raises(UpdateError, match="did not start"):
            self._update(running)

    def test_one_that_ends_after_taking_over_is_left_to_it(self, running):
        running.start(_Process(code=0))

        self._update(running)

    def test_one_that_never_says_it_runs_is_called_off(self, running):
        running.start(_Process(), marks=False)

        with pytest.raises(UpdateError, match="did not start"):
            self._update(running)

        assert (running.download.parent / "cancelled").exists()
        assert running.slept == pytest.approx(update._START_TIMEOUT_S)


class TestComingUp:
    def test_the_first_start_drops_the_version_before(self, machine):
        (machine.root / ".replaced").mkdir()
        (machine.root / ".replaced" / "snipux.exe").write_bytes(b"older")

        assert windows_portable.confirm(machine.target) is True
        assert machine.names() == {"snipux.exe", "_internal"}

    def test_every_other_start_has_nothing_to_drop(self, machine):
        assert windows_portable.confirm(machine.target) is False

    def test_one_that_cannot_be_moved_is_left_whole_for_the_next_start(
        self, machine, monkeypatch
    ):
        (machine.root / ".replaced").mkdir()
        (machine.root / ".replaced" / "snipux.exe").write_bytes(b"older")

        def refuse(source, destination):
            raise PermissionError("in use")

        monkeypatch.setattr(install.os, "rename", refuse)

        assert windows_portable.confirm(machine.target) is False
        assert (machine.root / ".replaced" / "snipux.exe").is_file()

    def test_removing_snipux_takes_the_version_before_with_it(self, machine):
        (machine.root / ".replaced").mkdir()

        windows_portable.remove_libraries(machine.target)

        assert machine.names() == {"snipux.exe"}


def test_the_release_attaches_the_file_it_asks_for():
    # release.yml and nightly.yml both build it through packages.yml.
    workflows = Path(__file__).resolve().parent.parent / ".github/workflows"

    packages = (workflows / "packages.yml").read_text(encoding="utf-8")
    assert f"dist/{windows_portable.ASSET_NAME} " in packages
    for caller in ("release.yml", "nightly.yml"):
        called = (workflows / caller).read_text(encoding="utf-8")
        assert "uses: ./.github/workflows/packages.yml" in called
