"""Stand-ins for the system ffmpeg the fast Windows recorder runs, so no test
ever starts a real one: a `Popen` that writes what ffmpeg would -- progress,
its video, a replay's pieces and their list -- and a `run` for the joins."""

from __future__ import annotations

import subprocess
from pathlib import Path


def _after(command: list[str], flag: str) -> str | None:
    return command[command.index(flag) + 1] if flag in command else None


class FakeStdin:
    def __init__(self, process: "FakeProcess"):
        self._process = process
        self.written = b""
        self.closed = False

    def write(self, data: bytes) -> int:
        self.written += data
        return len(data)

    def flush(self) -> None:
        if b"q" in self.written:
            self._process.quit()

    def close(self) -> None:
        self.closed = True


class FakeProcess:
    def __init__(self, ffmpeg: "FakeFfmpeg", command: list[str], kwargs: dict):
        self.ffmpeg = ffmpeg
        self.command = command
        self.kwargs = kwargs
        self.codec = _after(command, "-c:v")
        self.progress = Path(_after(command, "-progress"))
        self.output = Path(command[-1])
        self.stdin = FakeStdin(self)
        self.returncode = None
        self.killed = False
        if self.codec in ffmpeg.failing:
            kwargs["stderr"].write(f"{self.codec}: no capable device found\n".encode())
            kwargs["stderr"].flush()
            self.returncode = 1
        elif self.codec not in ffmpeg.silent:
            self.progress.write_text("frame=1\nout_time_us=0\nprogress=continue\n")

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if self.returncode is None:
            raise subprocess.TimeoutExpired(self.command, timeout)
        return self.returncode

    def kill(self) -> None:
        self.killed = True
        if self.returncode is None:
            self.returncode = -9

    def quit(self) -> None:
        if self.returncode is not None or self.ffmpeg.hangs:
            return
        seconds = self.ffmpeg.video_seconds.pop(0) if self.ffmpeg.video_seconds else 1.0
        with self.progress.open("a") as progress:
            progress.write(f"out_time_us={round(seconds * 1_000_000)}\nprogress=end\n")
        if "-segment_list" in self.command:
            self._write_pieces()
        else:
            self.output.write_bytes(b"video")
        self.returncode = 0

    def _write_pieces(self) -> None:
        listing = Path(_after(self.command, "-segment_list"))
        lines = []
        for index, (start, end) in enumerate(self.ffmpeg.pieces):
            name = Path(str(self.output) % index).name
            (listing.parent / name).write_bytes(b"piece")
            lines.append(f"{name},{start:.6f},{end:.6f}\n")
        listing.write_text("".join(lines))


class FakeFfmpeg:
    """`Popen` for ffmpeg. `failing` codecs end at once; `silent` ones never
    write a frame; with `hangs`, nothing answers `q`. Each `q` finishes a
    video `video_seconds.pop(0)` long, and a replay writes `pieces`."""

    def __init__(self, *, failing=(), silent=(), hangs=False, video_seconds=None, pieces=()):
        self.failing = set(failing)
        self.silent = set(silent)
        self.hangs = hangs
        self.video_seconds = list(video_seconds or [])
        self.pieces = list(pieces)
        self.launched: list[FakeProcess] = []

    def __call__(self, command, **kwargs):
        process = FakeProcess(self, command, kwargs)
        self.launched.append(process)
        return process


class FakeRun:
    """`subprocess.run` for the joins: each command is kept, its output
    written, unless `fail` says how many are to fail first."""

    def __init__(self, fail: int = 0):
        self.commands: list[list[str]] = []
        self.lists: list[dict[str, str]] = []
        self._fail = fail

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        self.lists.append({
            arg: Path(arg).read_text() for arg in command if arg.endswith(".txt")
        })
        if self._fail:
            self._fail -= 1
            return subprocess.CompletedProcess(command, 1, "", "concat: Invalid data")
        Path(command[-1]).write_bytes(b"joined")
        return subprocess.CompletedProcess(command, 0, "", "")


class FakeClock:
    def __init__(self, start: float = 100.0):
        self.now = start

    def __call__(self) -> float:
        return self.now


class FakeSystemSound:
    """`SystemSound` as the fast recorder builds it, writing a moment of
    silence into each of its writers when it finishes."""

    made: list["FakeSystemSound"] = []
    # How many frames of silence `finish` writes; 480 is ten milliseconds.
    finish_frames = 480

    def __init__(self, open_source=None, *, mix_into=None, apart=None,
                 open_microphone=None, source="system"):
        self.open_source = open_source
        self.source = source
        self.open_microphone = open_microphone
        self.writers = [mix_into, *(apart or ())]
        self.calls: list[tuple] = []
        FakeSystemSound.made.append(self)

    def start(self):
        self.calls.append(("start",))

    def begin(self, at):
        self.calls.append(("begin", at))

    def pause(self):
        self.calls.append(("pause",))

    def resume(self, seconds_out=None):
        self.calls.append(("resume",))

    def finish(self):
        self.calls.append(("finish",))
        for writer in self.writers:
            writer.write(self.finish_frames)
            writer.close()

    def take_warning(self):
        return None
