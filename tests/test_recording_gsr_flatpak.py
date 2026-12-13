"""gpu-screen-recorder as the Flatpak Bazzite ships, and the portal's one-time
question on Wayland desktops other than Hyprland. Processes and `/proc` are
faked; nothing is started."""

import signal
from pathlib import Path, PurePosixPath
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QRectF

from snipux.recording import gsr_launcher
from snipux.recording.gpu_screen_recorder import GpuScreenRecorderBackend
from snipux.recording.gsr_launcher import FLATPAK_ID, GsrLauncher
from snipux.replay.choices import ReplaySettings
from snipux.replay.buffer import ReplayTarget
from snipux.replay.gsr import GsrReplayBuffer


def _only_flatpak(name):
    return "/usr/bin/flatpak" if name == "flatpak" else None


def _installed(path: Path) -> bool:
    return FLATPAK_ID in str(path)


class _Process:
    pid = 4242

    def __init__(self, command):
        self.command = command
        Path(command[command.index("-o") + 1]).write_bytes(b"video")
        self.running = True

    def poll(self):
        return None if self.running else 0

    def send_signal(self, number):
        raise AssertionError("bubblewrap passes no signal on: it must not get one")

    def wait(self, timeout=None):
        self.running = False
        return 0


class TestWhichRecorder:
    def test_its_own_binary_first(self):
        launcher = GsrLauncher(lambda name: f"/usr/bin/{name}", _installed)

        assert launcher.prefix(Path("/out")) == ["/usr/bin/gpu-screen-recorder"]
        assert not launcher.is_flatpak()

    def test_then_the_flatpaks_command_line_with_the_output_folder_shared(self):
        launcher = GsrLauncher(_only_flatpak, _installed)

        folder = Path("/tmp/snipux-recording-1000")

        assert launcher.prefix(folder) == [
            "/usr/bin/flatpak", "run", "--command=gpu-screen-recorder",
            f"--filesystem={folder}", FLATPAK_ID,
        ]
        assert launcher.is_flatpak()

    def test_flatpak_without_the_app_is_nothing(self):
        launcher = GsrLauncher(_only_flatpak, lambda path: False)

        assert not launcher.found()
        assert launcher.prefix(Path("/out")) is None

    def test_a_per_user_install_counts(self, monkeypatch, tmp_path):
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
        (tmp_path / "flatpak" / "app" / FLATPAK_ID / "current" / "active").mkdir(parents=True)

        assert GsrLauncher(_only_flatpak).found()


def _proc(tmp_path, processes):
    """A `/proc` holding `processes`: pid -> (parent pid, comm)."""
    for pid, (parent, comm) in processes.items():
        folder = tmp_path / str(pid)
        folder.mkdir()
        (folder / "stat").write_text(f"{pid} ({comm}) S {parent} 1 1 0")
        (folder / "comm").write_text(comm + "\n")
    return tmp_path


class TestSignalsThroughTheSandbox:
    def test_the_recorder_is_found_under_bubblewrap(self, tmp_path):
        proc = _proc(tmp_path, {
            4242: (1, "bwrap"),
            4250: (4242, "bwrap"),
            4251: (4250, "gpu-screen-reco"),
            5000: (1, "gpu-screen-reco"),
        })

        assert gsr_launcher.recorder_pid(4242, proc) == 4251

    def test_a_name_with_brackets_and_spaces_is_read_from_the_last_one(self, tmp_path):
        proc = _proc(tmp_path, {4242: (1, "odd) (name"), 4243: (4242, "gpu-screen-reco")})

        assert gsr_launcher.recorder_pid(4242, proc) == 4243

    def test_none_found_is_the_process_itself(self, tmp_path):
        proc = _proc(tmp_path, {4242: (1, "bwrap")})

        assert gsr_launcher.recorder_pid(4242, proc) == 4242

    def test_the_native_recorder_is_signalled_directly(self):
        process = Mock()

        gsr_launcher.send_signal(process, signal.SIGINT, flatpak=False)

        process.send_signal.assert_called_once_with(signal.SIGINT)

    def test_the_flatpaks_is_signalled_inside(self, monkeypatch):
        sent = []
        monkeypatch.setattr(gsr_launcher, "recorder_pid", lambda pid: pid + 9)
        monkeypatch.setattr(gsr_launcher.os, "kill", lambda pid, number: sent.append((pid, number)))

        gsr_launcher.send_signal(Mock(pid=4242), signal.SIGINT, flatpak=True)

        assert sent == [(4251, signal.SIGINT)]


class TestRecordingWithTheFlatpak:
    @pytest.fixture
    def flatpak(self, monkeypatch, tmp_path_factory):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
        installed = tmp_path_factory.mktemp("flatpak")
        monkeypatch.setattr(gsr_launcher, "_flatpak_installs", lambda: (installed,))
        sent = []
        monkeypatch.setattr(
            gsr_launcher, "send_signal",
            lambda process, number, flatpak: sent.append((number, flatpak)),
        )
        return sent

    def test_it_is_available_and_records_into_a_shared_folder(self, flatpak, tmp_path):
        commands = []

        def popen(command, **_kw):
            commands.append(command)
            return _Process(command)

        backend = GpuScreenRecorderBackend(popen=popen, run=Mock(), which=_only_flatpak)
        assert backend.is_available()

        backend.start(QRectF(0, 0, 20, 10), str(tmp_path / "take.mp4"))
        backend.stop()

        assert commands[0][:5] == [
            "/usr/bin/flatpak", "run", "--command=gpu-screen-recorder",
            f"--filesystem={tmp_path}", FLATPAK_ID,
        ]
        assert flatpak == [(signal.SIGINT, True)]

    def test_instant_replay_uses_it_too(self, flatpak, tmp_path):
        commands = []

        def popen(command, **_kw):
            commands.append(command)
            process = Mock(poll=Mock(return_value=None))
            return process

        now = [0.0]

        def sleep(seconds):
            now[0] += seconds

        buffer = GsrReplayBuffer(
            popen=popen, which=_only_flatpak, clock=lambda: now[0], sleep=sleep
        )
        target = ReplayTarget(QRectF(0, 0, 1920, 1080), (1920, 1080))

        buffer.start(ReplaySettings(), target, tmp_path / "buffer")
        buffer.stop()

        assert commands[0][3] == f"--filesystem={tmp_path / 'buffer'}"
        assert flatpak == [(signal.SIGINT, True)]


class TestWhatToInstall:
    def test_where_flatpak_is_the_way_it_names_the_flatpak(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(gsr_launcher, "_flatpak_installs", lambda: ())

        reason = GpuScreenRecorderBackend(which=_only_flatpak).unavailable_reason()

        assert f"flatpak install flathub {FLATPAK_ID}" in reason


class TestThePortalAsksOnce:
    def test_full_screen_off_hyprland_restores_the_portals_session(self, monkeypatch, tmp_path):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
        commands = []

        def popen(command, **_kw):
            commands.append(command)
            return _Process(command)

        backend = GpuScreenRecorderBackend(
            popen=popen, run=Mock(), which=lambda name: f"/usr/bin/{name}"
        )
        backend.start(None, str(tmp_path / "take.mp4"))

        command = commands[0]
        assert command[command.index("-w") + 1] == "portal"
        assert command[command.index("-restore-portal-session") + 1] == "yes"
