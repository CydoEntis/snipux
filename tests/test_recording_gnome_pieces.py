"""Recording on GNOME: pausing, sound, and joining the pieces."""

import signal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import jeepney
import pytest
from PySide6.QtCore import QRectF
from jeepney import HeaderFields

from snipux import dbus, ffmpeg as ffmpeg_module
from snipux.recording import AUDIO_MIC, AUDIO_SYSTEM, RecordingPartsError
from snipux.recording.gnome import GnomeScreencastBackend
from snipux.recording.gnome.pulse_audio import PulseAudioCapture

from recording_fakes import fake_connection


# -- Linux pause and sound (#93): pieces joined, and sound beside them ------


class _FakeShell:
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


class _FakeFfmpeg:
    """`subprocess.run` for the system ffmpeg: answers `-i` with a length
    and writes whatever a join or a mux asks for."""

    def __init__(self, shell: _FakeShell, *, fail_on: str | None = None, lengths=None):
        self.shell = shell
        self.commands: list[list[str]] = []
        self.fail_on = fail_on
        self.lengths = lengths if lengths is not None else shell.lengths

    def __call__(self, command, **_kwargs):
        self.commands.append(command)
        if command[-2] == "-i":  # a length query: `ffmpeg -i <file>`, no output
            length = self.lengths.get(command[-1])
            report = "" if length is None else _duration_report(length)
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
        return [c for c in self.commands if "-map" in c]


def _duration_report(seconds: float) -> str:
    minutes, rest = divmod(seconds, 60)
    return f"  Duration: 00:{int(minutes):02d}:{rest:05.2f}, start: 0.000000, bitrate: N/A\n"


class _FakeAudioProcess:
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


def _ffmpeg_that_records_sound():
    return ffmpeg_module.Capabilities(binary="/usr/bin/ffmpeg", pulse_input=True, opus=True)


class _Clock:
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
    shell = _FakeShell()
    monkeypatch.setattr(dbus, "open_dbus_connection", shell.open)
    monkeypatch.setattr(ffmpeg_module, "probe", _ffmpeg_that_records_sound)
    run = _FakeFfmpeg(shell)
    popen = Mock(side_effect=_FakeAudioProcess)
    backend = GnomeScreencastBackend(run=run, popen=popen, clock=_Clock())
    return SimpleNamespace(
        backend=backend, shell=shell, run=run, popen=popen,
        path=f"{shell_dir}/rec.mp4", rect=QRectF(10, 20, 300, 200),
    )


class TestGnomePauseCapability:
    def test_cannot_pause_without_ffmpeg_and_says_why(self):
        backend = GnomeScreencastBackend()

        assert backend.can_pause is False
        assert "ffmpeg" in backend.pause_unavailable_reason()

    def test_can_pause_with_ffmpeg(self, monkeypatch):
        monkeypatch.setattr(ffmpeg_module, "probe", _ffmpeg_that_records_sound)

        backend = GnomeScreencastBackend()

        assert backend.can_pause is True
        assert backend.pause_unavailable_reason() is None


class TestGnomePauseAndResume:
    def test_pause_stops_the_piece_and_resume_starts_one_with_the_same_area(
        self, linux_recorder
    ):
        r = linux_recorder
        r.backend.start(r.rect, r.path)

        assert r.backend.pause() is True
        r.backend.resume()

        assert r.shell.members() == ["ScreencastArea", "StopScreencast", "ScreencastArea"]
        first, second = (body for member, body in r.shell.calls if member == "ScreencastArea")
        assert first[:4] == second[:4] == (10, 20, 300, 200)
        assert first[5] == second[5]  # frame rate and cursor alike
        assert second[4] == f"{r.path}.part2"

    def test_a_paused_whole_screen_resumes_as_the_whole_screen(self, linux_recorder):
        r = linux_recorder
        r.backend.start(None, r.path)
        r.backend.pause()
        r.backend.resume()

        assert r.shell.members() == ["Screencast", "StopScreencast", "Screencast"]

    def test_pause_without_ffmpeg_does_nothing(self, linux_recorder, monkeypatch):
        r = linux_recorder
        r.backend.start(r.rect, r.path)
        monkeypatch.setattr(ffmpeg_module, "probe", lambda: None)

        assert r.backend.pause() is False
        assert r.shell.members() == ["ScreencastArea"]


class TestGnomeStopJoinsThePieces:
    def test_stop_joins_every_piece_in_order_into_the_first_ones_file(self, linux_recorder):
        r = linux_recorder
        final = r.backend.start(r.rect, r.path)
        r.backend.pause()
        r.backend.resume()
        r.backend.pause()
        r.backend.resume()

        r.backend.stop()

        (join,) = r.run.joins()
        assert join[join.index("-c") + 1] == "copy"  # streams copied, not re-encoded
        listing_path = join[join.index("-i") + 1]
        pieces = [final, f"{r.path}.part2.webm", f"{r.path}.part3.webm"]
        assert Path(final).read_bytes() == b"joined"
        # The pieces and the list go once the join is checked.
        assert not any(Path(p).exists() for p in pieces[1:])
        assert not Path(listing_path).exists()

    def test_the_join_lists_the_pieces_in_the_order_they_were_recorded(
        self, linux_recorder, monkeypatch
    ):
        r = linux_recorder
        final = r.backend.start(r.rect, r.path)
        r.backend.pause()
        r.backend.resume()
        listed = []
        real_write_text = Path.write_text

        def remember(path, text, *args, **kwargs):
            listed.append(text)
            return real_write_text(path, text, *args, **kwargs)

        monkeypatch.setattr(Path, "write_text", remember)

        r.backend.stop()

        assert listed == [f"file '{final}'\nfile '{r.path}.part2.webm'\n"]

    def test_a_recording_never_paused_or_voiced_never_runs_ffmpeg(self, linux_recorder):
        r = linux_recorder
        final = r.backend.start(r.rect, r.path)

        r.backend.stop()

        assert r.run.commands == []
        assert r.popen.call_count == 0
        assert Path(final).read_bytes() == b"piece"

    def test_a_failed_join_keeps_every_piece_and_hands_them_back_in_order(
        self, monkeypatch, shell_dir
    ):
        shell = _FakeShell()
        monkeypatch.setattr(dbus, "open_dbus_connection", shell.open)
        monkeypatch.setattr(ffmpeg_module, "probe", _ffmpeg_that_records_sound)
        run = _FakeFfmpeg(shell, fail_on="concat")
        backend = GnomeScreencastBackend(run=run, popen=Mock(), clock=_Clock())
        path = f"{shell_dir}/rec.mp4"
        final = backend.start(QRectF(0, 0, 10, 10), path)
        backend.pause()
        backend.resume()

        with pytest.raises(RecordingPartsError) as raised:
            backend.stop()

        assert raised.value.parts == [final, f"{path}.part2.webm"]
        assert all(Path(part).read_bytes() == b"piece" for part in raised.value.parts)

    def test_a_join_that_comes_out_short_is_a_failed_join(self, monkeypatch, shell_dir):
        shell = _FakeShell()
        monkeypatch.setattr(dbus, "open_dbus_connection", shell.open)
        monkeypatch.setattr(ffmpeg_module, "probe", _ffmpeg_that_records_sound)
        run = _FakeFfmpeg(shell)
        backend = GnomeScreencastBackend(run=run, popen=Mock(), clock=_Clock())
        path = f"{shell_dir}/rec.mp4"
        backend.start(QRectF(0, 0, 10, 10), path)
        backend.pause()
        backend.resume()
        real_call = run.__call__

        def short(command, **kwargs):
            result = real_call(command, **kwargs)
            if "concat" in command:
                run.lengths[command[-1]] = 1.0  # 4s of pieces, 1s joined
            return result

        backend._run = short

        with pytest.raises(RecordingPartsError):
            backend.stop()

    def test_a_join_that_reports_longer_than_its_pieces_is_kept(self, monkeypatch, shell_dir):
        # Shell sends frames only when the screen changes, and a file's
        # reported length counts its last frame as lasting a whole frame
        # interval -- a still screen joins to a file reporting a second or
        # so more than its pieces. Nothing is lost, so the join stands.
        shell = _FakeShell()
        monkeypatch.setattr(dbus, "open_dbus_connection", shell.open)
        monkeypatch.setattr(ffmpeg_module, "probe", _ffmpeg_that_records_sound)
        run = _FakeFfmpeg(shell)
        backend = GnomeScreencastBackend(run=run, popen=Mock(), clock=_Clock())
        path = f"{shell_dir}/rec.mp4"
        final = backend.start(QRectF(0, 0, 10, 10), path)
        backend.pause()
        backend.resume()
        real_call = run.__call__

        def long(command, **kwargs):
            result = real_call(command, **kwargs)
            if "concat" in command:
                run.lengths[command[-1]] = 5.06  # 4.0s of pieces
            return result

        backend._run = long

        backend.stop()

        assert Path(final).read_bytes() == b"joined"

    def test_discard_while_paused_removes_every_piece_and_joins_nothing(
        self, linux_recorder
    ):
        r = linux_recorder
        r.backend.set_audio_source(AUDIO_SYSTEM)
        final = r.backend.start(r.rect, r.path)
        r.backend.pause()
        r.backend.resume()
        r.backend.pause()

        r.backend.discard()

        assert r.run.joins() == [] and r.run.muxes() == []
        leftovers = [p for p in Path(r.path).parent.iterdir()]
        assert leftovers == [], leftovers
        assert not Path(final).exists()


class TestGnomeRecordsSound:
    def test_system_sound_is_the_default_outputs_monitor(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(AUDIO_SYSTEM)

        r.backend.start(r.rect, r.path)

        command = r.popen.call_args[0][0]
        assert command[command.index("-f") + 1] == "pulse"
        assert command[command.index("-i") + 1] == "@DEFAULT_MONITOR@"

    def test_the_mic_is_the_default_input(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(AUDIO_MIC)

        r.backend.start(r.rect, r.path)

        command = r.popen.call_args[0][0]
        assert command[command.index("-i") + 1] == "@DEFAULT_SOURCE@"

    def test_the_sound_starts_before_shell_is_asked(self, linux_recorder, monkeypatch):
        # Sound caught during Shell's ~400ms start is trimmed at the join;
        # sound that began after the video would leave a gap at the front.
        r = linux_recorder
        order = []
        r.popen.side_effect = lambda command, **kw: (
            order.append("sound") or _FakeAudioProcess(command)
        )
        monkeypatch.setattr(
            dbus, "open_dbus_connection",
            lambda bus: order.append("shell") or r.shell.open(bus),
        )
        r.backend.set_audio_source(AUDIO_SYSTEM)

        r.backend.start(r.rect, r.path)

        assert order == ["sound", "shell"]

    def test_stop_puts_the_sound_on_the_video_lined_up(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(AUDIO_SYSTEM)
        final = r.backend.start(r.rect, r.path)

        r.backend.stop()

        (mux,) = r.run.muxes()
        # Video and sound copied, not re-encoded; the sound trimmed by how
        # long it ran before the video began.
        assert mux[mux.index("-c") + 1] == "copy"
        assert "-ss" in mux
        assert float(mux[mux.index("-ss") + 1]) > 0
        assert Path(final).read_bytes() == b"joined"
        # The sound file goes once it is on the video.
        assert not Path(f"{r.path}.audio1.mka").exists()

    def test_sound_is_stopped_the_way_ffmpeg_finishes_a_file(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(AUDIO_MIC)
        r.backend.start(r.rect, r.path)
        process = r.backend._pieces[0].audio._process

        r.backend.stop()

        assert process.signals == [signal.SIGINT]

    def test_a_paused_recording_with_sound_gets_sound_on_every_piece(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(AUDIO_SYSTEM)
        r.backend.start(r.rect, r.path)
        r.backend.pause()
        r.backend.resume()

        r.backend.stop()

        assert r.popen.call_count == 2
        assert len(r.run.muxes()) == 2
        assert len(r.run.joins()) == 1

    def test_without_an_ffmpeg_that_records_sound_the_recording_is_silent(
        self, linux_recorder, monkeypatch
    ):
        r = linux_recorder
        monkeypatch.setattr(
            ffmpeg_module, "probe",
            lambda: ffmpeg_module.Capabilities("/usr/bin/ffmpeg", pulse_input=False, opus=True),
        )
        r.backend.set_audio_source(AUDIO_SYSTEM)

        r.backend.start(r.rect, r.path)
        r.backend.stop()

        assert r.popen.call_count == 0
        assert r.run.commands == []


def _signal(member, *body, kind=None):
    return SimpleNamespace(
        header=SimpleNamespace(
            message_type=kind or jeepney.MessageType.signal,
            fields={HeaderFields.member: member},
        ),
        body=body,
    )


class _Delivered:
    """`connection.receive`: what the bus has delivered, then nothing."""

    def __init__(self, *messages):
        self.messages = list(messages)

    def __call__(self, *, timeout=None):
        assert timeout == 0, "a tick must not wait"
        if not self.messages:
            raise TimeoutError
        message = self.messages.pop(0)
        if isinstance(message, Exception):
            raise message
        return message


class TestGnomeNoticesAScreencastThatEnds:
    SERVICE = "org.gnome.Shell.Screencast"

    def _running_after(self, r, *messages):
        r.backend.start(r.rect, r.path)
        r.shell.connections[-1].receive = _Delivered(*messages)
        return r.backend.is_running()

    def test_an_error_from_shell_is_the_end(self, linux_recorder):
        r = linux_recorder
        assert not self._running_after(r, _signal("Error", "domain", "out of space"))
        # And stays it, with nothing more to read.
        assert not r.backend.is_running()

    def test_shells_recorder_going_away_is_the_end(self, linux_recorder):
        assert not self._running_after(
            linux_recorder, _signal("NameOwnerChanged", self.SERVICE, ":1.9", "")
        )

    def test_the_bus_going_away_is_the_end(self, linux_recorder):
        assert not self._running_after(linux_recorder, ConnectionResetError())

    def test_nothing_delivered_is_still_running(self, linux_recorder):
        assert self._running_after(linux_recorder)

    def test_our_own_call_starting_the_service_is_not_the_end(self, linux_recorder):
        assert self._running_after(
            linux_recorder,
            _signal("NameOwnerChanged", self.SERVICE, "", ":1.9"),
            _signal("NameAcquired", ":1.12"),
            _signal("Error", kind=jeepney.MessageType.method_return),
        )

    def test_a_paused_recording_is_running(self, linux_recorder):
        r = linux_recorder
        r.backend.start(r.rect, r.path)
        r.backend.pause()

        assert r.backend.is_running()

    def test_it_asks_the_bus_before_asking_shell(self, linux_recorder):
        r = linux_recorder
        r.backend.start(r.rect, r.path)
        connection = r.shell.connections[-1]

        sent = [call.args[0] for call in connection.send.call_args_list]
        rules = [message.body[0] for message in sent]
        assert all(m.header.fields[HeaderFields.member] == "AddMatch" for m in sent)
        assert any("member='Error'" in rule for rule in rules)
        assert any(f"arg0='{self.SERVICE}'" in rule for rule in rules)
        names = [call[0] for call in connection.mock_calls]
        assert names.index("send") < names.index("send_and_get_reply")


class TestGnomeStopThatFailsHandsOverItsPieces:
    def _stop_fails_with(self, r, answer):
        connection = r.shell.connections[-1]
        connection.send_and_get_reply = Mock(
            side_effect=answer if isinstance(answer, Exception) else None,
            return_value=answer,
        )
        with pytest.raises(RecordingPartsError) as raised:
            r.backend.stop()
        assert connection.close.called
        return raised.value

    def test_the_one_piece_there_is(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(AUDIO_SYSTEM)
        final = r.backend.start(r.rect, r.path)

        error = self._stop_fails_with(r, Mock(body=(False,)))

        assert error.parts == [final]
        assert error.sound == [f"{r.path}.audio1.mka"]

    def test_a_shell_that_never_answers(self, linux_recorder):
        r = linux_recorder
        final = r.backend.start(r.rect, r.path)

        error = self._stop_fails_with(r, TimeoutError())

        assert error.parts == [final]
        assert "did not answer" in str(error)

    def test_every_piece_of_a_paused_one(self, linux_recorder):
        r = linux_recorder
        final = r.backend.start(r.rect, r.path)
        r.backend.pause()
        r.backend.resume()

        error = self._stop_fails_with(r, Mock(body=(False,)))

        assert error.parts == [final, f"{r.path}.part2.webm"]
        # And none of them is handed to the recording after it.
        assert r.backend._pieces == []

    def test_a_start_that_is_never_answered_lets_go_of_the_connection(
        self, monkeypatch, linux_recorder
    ):
        r = linux_recorder
        r.backend.set_audio_source(AUDIO_SYSTEM)
        connection = fake_connection(reply_error=TimeoutError())
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(TimeoutError):
            r.backend.start(r.rect, r.path)

        assert connection.close.called
        # Nor is a sound capture left running beside nothing.
        assert not Path(f"{r.path}.audio1.mka").exists()


class TestGnomeSoundThatFails:
    def _dying(self, r, *, writes=True, which=1):
        """Sound captures of which the `which`th gives up at once."""
        made = []

        def popen(command, **kwargs):
            process = _FakeAudioProcess(command)
            made.append(process)
            if len(made) == which:
                process._running = False
                if not writes:
                    Path(command[-1]).unlink()
                process.stdout = iter([])
            return process

        r.popen.side_effect = popen
        r.backend.set_audio_source(AUDIO_SYSTEM)
        r.backend.start(r.rect, r.path)

    def test_it_is_said_while_there_is_time_to_start_again(self, linux_recorder):
        r = linux_recorder
        self._dying(r)

        assert "sound stopped" in r.backend.take_warning()
        assert r.backend.take_warning() is None  # once

    def test_a_recording_whose_sound_is_fine_warns_of_nothing(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(AUDIO_SYSTEM)
        r.backend.start(r.rect, r.path)
        r.backend.pause()
        assert r.backend.take_warning() is None
        r.backend.resume()
        r.backend.stop()

        assert r.backend.take_warning() is None

    def test_a_recording_with_no_sound_at_all_says_so_when_it_stops(
        self, linux_recorder
    ):
        r = linux_recorder
        self._dying(r, writes=False)
        r.backend.stop()

        assert "silent" in r.backend.take_warning()

    def test_a_sound_program_that_will_not_start_costs_only_the_sound(
        self, linux_recorder
    ):
        r = linux_recorder
        r.popen.side_effect = PermissionError("not allowed")
        r.backend.set_audio_source(AUDIO_SYSTEM)

        final = r.backend.start(r.rect, r.path)
        r.backend.stop()

        assert Path(final).exists()
        assert "not allowed" in r.backend.take_warning()

    def test_a_piece_without_sound_is_given_silence(self, linux_recorder):
        # The join takes which streams there are from the first piece, so
        # one without a track lost the sound of all of them.
        r = linux_recorder
        self._dying(r, writes=False)
        r.backend.pause()
        r.backend.resume()

        r.backend.stop()

        silent, voiced = r.run.muxes()
        assert "anullsrc=r=48000:cl=stereo" in silent
        assert silent[silent.index("-c:a") + 1] == "libopus"
        assert silent[silent.index("-c:v") + 1] == "copy"
        assert "anullsrc=r=48000:cl=stereo" not in voiced

    def test_sound_that_could_not_be_lined_up_is_kept(self, linux_recorder):
        r = linux_recorder
        self._dying(r)  # a file, and no word of when it began
        r.backend.stop()

        assert Path(f"{r.path}.audio1.mka").read_bytes() == b"sound"


class TestPulseAudioCaptureStartTime:
    def test_the_first_sample_is_the_least_buffered_estimate(self):
        clock = iter([10.50, 10.80]).__next__
        process = Mock()
        process.stdout = iter(["out_time_us=200000\n", "out_time_us=450000\n"])
        process.stderr = iter([])
        capture = PulseAudioCapture(
            "/usr/bin/ffmpeg", AUDIO_SYSTEM, "/tmp/a.mka",
            popen=lambda *a, **k: process, clock=clock,
        )

        capture.start()
        for reader in capture._readers:
            reader.join(timeout=1)

        # 10.50 - 0.20 = 10.30 and 10.80 - 0.45 = 10.35: the smaller.
        assert capture.started_at() == pytest.approx(10.30)

    def test_ffmpegs_own_first_sample_time_wins_over_the_estimate(self):
        # Measured: the progress estimate runs late by however long the
        # pipe held each line; the input's reported start does not.
        process = Mock()
        process.stdout = iter(["out_time_us=200000\n"])
        process.stderr = iter([
            "Input #0, pulse, from '@DEFAULT_MONITOR@':\n",
            "  Duration: N/A, start: 1790007196.188887, bitrate: 1536 kb/s\n",
        ])
        capture = PulseAudioCapture(
            "/usr/bin/ffmpeg", AUDIO_SYSTEM, "/tmp/a.mka",
            popen=lambda *a, **k: process, clock=lambda: 1790007197.0,
        )

        capture.start()
        for reader in capture._readers:
            reader.join(timeout=1)

        assert capture.started_at() == pytest.approx(1790007196.188887)

    def test_no_samples_written_is_no_start_time(self):
        process = Mock()
        process.stdout = iter(["out_time_us=0\n", "out_time_us=N/A\n"])
        process.stderr = iter([])
        capture = PulseAudioCapture(
            "/usr/bin/ffmpeg", AUDIO_MIC, "/tmp/a.mka",
            popen=lambda *a, **k: process, clock=lambda: 5.0,
        )

        capture.start()
        for reader in capture._readers:
            reader.join(timeout=1)

        assert capture.started_at() is None
