"""`trim_recording`, `cut_silence` and `export_recording`, over the recording
editor's own edit and silence finder, with stand-ins for what decodes and
encodes: no recording is read, no sound listened to, no ffmpeg run."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QSize, Signal

from mcp_support import call, qapp, tools, words_in  # noqa: F401
from snipux import config
from snipux.mcp.toolbox import ToolError
from snipux.mcp.tools import Cutter
from snipux.mcp.tools.footage import Footage
from snipux.player.silence.finding import Loudness

LOUD, QUIET = -20.0, -70.0
# Ten seconds, a twentieth of a second each, quiet from 3 s to 7 s.
LEVELS = [LOUD] * 150 + [QUIET] * 200 + [LOUD] * 150


class Export(QObject):
    """An exporter that writes a megabyte and a half, or fails. At once: a
    test that waits on an event loop is cut short once any test before it has
    asked the application to quit (`test_mcp_session._run_events_until`)."""

    progressed = Signal(float)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, destination: Path, fail: str = ""):
        super().__init__()
        self.destination = destination
        self._fail = fail

    def start(self) -> None:
        if self._fail:
            self.failed.emit(self._fail)
            return
        self.destination.write_bytes(b"\0" * 1_500_000)
        self.finished.emit(str(self.destination))

    def cancel(self) -> None:
        pass


class Listening(QObject):
    """`LoudnessProbe`, hearing `LEVELS` at once."""

    ready = Signal(object)
    failed = Signal(str)
    levels = LEVELS

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path = path

    def start(self) -> None:
        self.ready.emit(Loudness(0.0, 0.02, list(self.levels)))

    def stop(self) -> None:
        pass


class Editing:
    """What the cutter was asked to write."""

    def __init__(self, *, ffmpeg=None, sound=True, fail=""):
        self.ffmpeg = ffmpeg
        self.sound = sound
        self.fail = fail
        self.written: list[dict] = []

    def read(self, path: Path) -> Footage:
        if path.suffix == ".txt":
            raise ToolError(f"{path.name} is not a recording Snipux can read.")
        return Footage(10.0, 30.0, QSize(640, 360), self.sound)

    def exporter(self, clip, format_id, destination, binary):
        trim = clip.edit.trim
        self.written.append({
            "format": format_id, "destination": destination, "binary": binary,
            "kept": (trim.start, trim.end), "cuts": list(trim.cuts),
        })
        return Export(destination, self.fail)

    def cutter(self) -> Cutter:
        return Cutter(self.read, self.exporter, lambda: self.ffmpeg, Listening)


def recording(tmp_path, name="take.mp4") -> Path:
    path = tmp_path / name
    path.write_bytes(b"\0" * 100)
    return path


def run(editing: Editing, name: str, **arguments) -> dict:
    return call(tools(cutter=editing.cutter()), name, **arguments)


class TestTrimming:
    def test_what_is_kept_is_written_beside_it_and_put_on_recent(self, tmp_path):
        source = recording(tmp_path)
        editing = Editing()

        result = run(editing, "trim_recording", path=str(source), start=2, end=5)

        assert result["isError"] is False
        written = editing.written[0]
        assert written["kept"] == (2.0, 5.0)
        assert written["destination"] == tmp_path / "take (trimmed).mp4"
        assert written["format"] == "mp4" and written["binary"] is None
        assert "3.0 seconds" in words_in(result) and "1.5 MB" in words_in(result)
        assert config.load_recent_captures()[0] == tmp_path / "take (trimmed).mp4"
        assert source.read_bytes() == b"\0" * 100

    @pytest.mark.parametrize("start,end,said", [
        (-1, 5, "'start'"), (10, 12, "'start'"), (2, 11, "past the end"), (4, 4.2, "at least"),
    ])
    def test_a_range_outside_the_recording_is_refused(self, tmp_path, start, end, said):
        editing = Editing()

        result = run(editing, "trim_recording", path=str(recording(tmp_path)), start=start, end=end)

        assert result["isError"] is True
        assert said in words_in(result)
        assert editing.written == []

    def test_a_webm_stays_one_with_ffmpeg(self, tmp_path):
        editing = Editing(ffmpeg="/usr/bin/ffmpeg")

        run(editing, "trim_recording", path=str(recording(tmp_path, "take.webm")), start=1, end=4)

        assert editing.written[0]["format"] == "webm"
        assert editing.written[0]["binary"] == "/usr/bin/ffmpeg"

    def test_without_ffmpeg_a_webm_becomes_an_mp4_and_says_so(self, tmp_path):
        editing = Editing()

        result = run(
            editing, "trim_recording", path=str(recording(tmp_path, "take.webm")), start=1, end=4
        )

        assert editing.written[0]["format"] == "mp4"
        assert "no ffmpeg" in words_in(result)

    def test_a_file_that_is_no_recording_is_said_so(self, tmp_path):
        notes = tmp_path / "notes.txt"
        notes.write_text("hello")

        result = run(Editing(), "trim_recording", path=str(notes), start=1, end=4)

        assert result["isError"] is True
        assert "not a recording" in words_in(result)


class TestExporting:
    def test_a_gif_of_the_whole_of_it(self, tmp_path):
        editing = Editing()

        result = run(editing, "export_recording", path=str(recording(tmp_path)), format="gif")

        assert editing.written[0]["destination"] == tmp_path / "take.gif"
        assert editing.written[0]["kept"] == (0.0, 10.0)
        assert "10.0 seconds" in words_in(result)

    def test_part_of_it(self, tmp_path):
        editing = Editing()

        run(editing, "export_recording", path=str(recording(tmp_path)), format="gif", start=6)

        assert editing.written[0]["kept"] == (6.0, 10.0)
        assert editing.written[0]["destination"] == tmp_path / "take (trimmed).gif"

    def test_the_recording_as_it_is_is_not_written_again(self, tmp_path):
        editing = Editing()

        result = run(editing, "export_recording", path=str(recording(tmp_path)), format="mp4")

        assert result["isError"] is False
        assert "Nothing to write" in words_in(result)
        assert editing.written == []

    @pytest.mark.parametrize("format_id", ["webm", "m4a"])
    def test_what_needs_ffmpeg_says_so_without_it(self, tmp_path, format_id):
        editing = Editing()

        result = run(editing, "export_recording", path=str(recording(tmp_path)), format=format_id)

        assert result["isError"] is True
        assert "needs ffmpeg" in words_in(result)
        assert editing.written == []

    def test_with_ffmpeg_a_webm_is_written(self, tmp_path):
        editing = Editing(ffmpeg="/usr/bin/ffmpeg")

        run(editing, "export_recording", path=str(recording(tmp_path)), format="webm")

        assert editing.written[0]["destination"] == tmp_path / "take.webm"

    def test_the_sound_alone_needs_some_sound(self, tmp_path):
        editing = Editing(ffmpeg="/usr/bin/ffmpeg", sound=False)

        result = run(editing, "export_recording", path=str(recording(tmp_path)), format="m4a")

        assert result["isError"] is True
        assert "no sound" in words_in(result)

    def test_a_failed_export_says_why(self, tmp_path):
        editing = Editing(fail="the disk is full")

        result = run(editing, "export_recording", path=str(recording(tmp_path)), format="gif")

        assert result["isError"] is True
        assert "the disk is full" in words_in(result)


class TestCuttingSilence:
    def test_each_pause_is_cut_short_of_the_sound_either_side(self, tmp_path):
        editing = Editing()

        result = run(editing, "cut_silence", path=str(recording(tmp_path)))

        assert result["isError"] is False
        assert editing.written[0]["cuts"] == [(3.25, 6.75)]
        assert editing.written[0]["destination"] == tmp_path / "take (trimmed).mp4"
        assert "Cut 1 pause, 3.5 seconds" in words_in(result)

    def test_a_recording_with_no_sound_has_no_silence_to_cut(self, tmp_path):
        editing = Editing(sound=False)

        result = run(editing, "cut_silence", path=str(recording(tmp_path)))

        assert result["isError"] is True
        assert editing.written == []

    def test_with_no_pause_nothing_is_written(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Listening, "levels", [LOUD] * 500)
        editing = Editing()

        result = run(editing, "cut_silence", path=str(recording(tmp_path)))

        assert result["isError"] is False
        assert "No pause" in words_in(result)
        assert editing.written == []
