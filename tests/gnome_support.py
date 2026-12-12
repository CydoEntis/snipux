"""A GNOME recorder over a fake Shell and a fake ffmpeg: no test may run a
real one of either."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QRectF
from jeepney import HeaderFields

from snipux import dbus, ffmpeg as ffmpeg_module
from snipux.recording.gnome import GnomeScreencastBackend


class FakeShell:
    """`open_dbus_connection` for a Shell that records: each start writes a
    piece file Shell-style (".webm" appended), each stop answers True.
    `lengths` is what a fake `ffmpeg -i` reports for each file."""

    def __init__(self, length: float = 2.0):
        self.calls: list[tuple[str, tuple]] = []
        self.connections: list[Mock] = []
        self.lengths: dict[str, float] = {}
        self._length = length

    def open(self, bus):
        connection = Mock()
        connection.send_and_get_reply = Mock(side_effect=self._reply)
        self.connections.append(connection)
        return connection

    def _reply(self, message, *, timeout=None):
        member = message.header.fields[HeaderFields.member]
        # A Shell that has hung answers nothing, ever.
        assert timeout is not None, f"{member} waits for Shell without a limit"
        self.calls.append((member, message.body))
        if member in ("ScreencastArea", "Screencast"):
            requested = message.body[-2]
            written = requested if requested.endswith(".webm") else f"{requested}.webm"
            Path(written).write_bytes(b"piece")
            self.lengths[written] = self._length
            return Mock(body=(True, written))
        return Mock(body=(True,))

    def members(self) -> list[str]:
        return [member for member, _body in self.calls]


class FakeFfmpeg:
    """`subprocess.run` for the system ffmpeg: answers `-i` with a length
    and writes whatever a join or a mux asks for."""

    def __init__(self, shell: FakeShell, *, fail_on: str | None = None, lengths=None):
        self.shell = shell
        self.commands: list[list[str]] = []
        self.fail_on = fail_on
        self.lengths = lengths if lengths is not None else shell.lengths

    def __call__(self, command, **_kwargs):
        self.commands.append(command)
        if command[-2] == "-i":  # a length query: `ffmpeg -i <file>`, no output
            length = self.lengths.get(command[-1])
            report = "" if length is None else duration_report(length)
            return Mock(returncode=1, stderr=report, stdout="")
        if self.fail_on and self.fail_on in command:
            return Mock(returncode=1, stderr="Invalid data found", stdout="")
        output = command[-1]
        if "concat" in command:
            listing = Path(command[command.index("-i") + 1]).read_text()
            inputs = [line[len("file '"):-1] for line in listing.splitlines()]
            self.lengths[output] = sum(self.lengths[path] for path in inputs)
        else:  # a mux: the video's length
            self.lengths[output] = self.lengths[command[command.index("-i") + 1]]
        Path(output).write_bytes(b"joined")
        return Mock(returncode=0, stderr="", stdout="")

    def joins(self) -> list[list[str]]:
        return [c for c in self.commands if "concat" in c]

    def muxes(self) -> list[list[str]]:
        return [c for c in self.commands if "-map" in c and "concat" not in c]


def duration_report(seconds: float) -> str:
    minutes, rest = divmod(seconds, 60)
    return f"  Duration: 00:{int(minutes):02d}:{rest:05.2f}, start: 0.000000, bitrate: N/A\n"


class FakeAudioProcess:
    """What `Popen` hands back for a sound capture: progress on stdout, and
    the file written when it starts."""

    def __init__(self, command, **_kwargs):
        self.command = command
        Path(command[-1]).write_bytes(b"sound")
        # Two progress reports; the smaller start estimate wins.
        self.stdout = iter(["out_time_us=300000\n", "progress=continue\n", "out_time_us=500000\n"])
        self.stderr = iter([])
        self.signals: list[int] = []
        self._running = True

    def poll(self):
        return None if self._running else 0

    def send_signal(self, number):
        self.signals.append(number)
        self._running = False

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self._running = False


def ffmpeg_that_records_sound():
    return ffmpeg_module.Capabilities(binary="/usr/bin/ffmpeg", pulse_input=True, opus=True)


class Clock:
    """Wall clock for the backend and the sound capture, stepping 0.1s a read."""

    def __init__(self, start: float = 1000.0):
        self.now = start

    def __call__(self) -> float:
        self.now += 0.1
        return self.now


@pytest.fixture
def shell_dir(monkeypatch, tmp_path) -> str:
    """`tmp_path` as GNOME Shell names a file: a POSIX absolute path, the
    only kind `_finish_start` accepts. On the Windows runner that is the
    path without its drive, which resolves against the current drive -- so
    the test runs from inside `tmp_path`, which puts it on the right one.
    """
    monkeypatch.chdir(tmp_path)
    return "/" + tmp_path.relative_to(tmp_path.anchor).as_posix()


@pytest.fixture
def linux_recorder(monkeypatch, shell_dir):
    """A GNOME backend over a fake Shell and a fake ffmpeg, recording into
    `shell_dir`, with a system ffmpeg that can record sound."""
    shell = FakeShell()
    monkeypatch.setattr(dbus, "open_dbus_connection", shell.open)
    monkeypatch.setattr(ffmpeg_module, "probe", ffmpeg_that_records_sound)
    run = FakeFfmpeg(shell)
    popen = Mock(side_effect=FakeAudioProcess)
    backend = GnomeScreencastBackend(run=run, popen=popen, clock=Clock())
    return SimpleNamespace(
        backend=backend, shell=shell, run=run, popen=popen,
        path=f"{shell_dir}/rec.mp4", rect=QRectF(10, 20, 300, 200),
    )
