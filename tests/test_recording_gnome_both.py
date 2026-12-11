"""Recording on GNOME with the microphone and the computer's sound at once:
a capture of each beside every piece, joined as three tracks."""

from pathlib import Path

import pytest

from snipux.recording import AUDIO_BOTH, AUDIO_MIC, AUDIO_SYSTEM, RecordingOptions
from snipux.recording import RecordingPartsError, lost_sound
from snipux.recording.gnome import GnomeScreencastBackend

from gnome_support import (  # noqa: F401 - fixtures
    FakeAudioProcess,
    linux_recorder,
    shell_dir,
)

MONITOR, DEFAULT_MIC = "@DEFAULT_MONITOR@", "@DEFAULT_SOURCE@"


def _device(command):
    return command[command.index("-i") + 1]


def _mic_that(r, *, dies=False, fails=None, pieces=(1,)):
    """The microphone's capture, which on the `pieces`th piece writes
    nothing (`dies`) or will not start (`fails`)."""
    made = []

    def popen(command, **kwargs):
        if _device(command) != DEFAULT_MIC:
            return FakeAudioProcess(command)
        made.append(command)
        if len(made) in pieces and fails is not None:
            raise fails
        process = FakeAudioProcess(command)
        if len(made) in pieces and dies:
            Path(command[-1]).unlink()
            process.stdout = iter([])
            process._running = False
        return process

    r.popen.side_effect = popen


@pytest.fixture
def both(linux_recorder):
    linux_recorder.backend.set_audio_source(AUDIO_BOTH)
    return linux_recorder


def _streams(mux):
    return [mux[i + 1] for i, word in enumerate(mux) if word == "-map"]


class TestBothAreOffered:
    def test_the_recorder_takes_both_at_once(self):
        backend = GnomeScreencastBackend()

        backend.set_audio_source(AUDIO_BOTH)

        assert backend.mixes_sound
        assert backend.audio_source == AUDIO_BOTH


class TestTwoCaptures:
    def test_each_sound_is_captured_to_a_file_of_its_own(self, both):
        both.backend.start(both.rect, both.path)

        commands = [call.args[0] for call in both.popen.call_args_list]
        assert [_device(c) for c in commands] == [MONITOR, DEFAULT_MIC]
        assert [c[-1] for c in commands] == [
            f"{both.path}.audio1.system.mka", f"{both.path}.audio1.mic.mka",
        ]

    def test_the_chosen_microphone_is_the_one_heard(self, both):
        both.backend.set_options(RecordingOptions(microphone="alsa_input.usb"))

        both.backend.start(both.rect, both.path)

        command = both.popen.call_args_list[1].args[0]
        assert _device(command) == "alsa_input.usb"

    def test_both_are_stopped_with_the_piece(self, both):
        both.backend.start(both.rect, both.path)
        processes = [sound._process for sound in both.backend._pieces[0].sounds]

        both.backend.stop()

        assert all(process.signals for process in processes)


class TestTheJoin:
    def test_the_mix_comes_first_then_each_sound_alone(self, both):
        final = both.backend.start(both.rect, both.path)

        both.backend.stop()

        (mux,) = both.run.muxes()
        assert _streams(mux) == ["0:v:0", "[mix]", "[b1]", "[b2]"]
        graph = mux[mux.index("-filter_complex") + 1]
        assert "[a1][a2]amix=inputs=2" in graph
        assert mux[mux.index("-c:v") + 1] == "copy"
        assert mux[mux.index("-c:a") + 1] == "libopus"
        # The computer's sound is input 1 and the microphone input 2.
        inputs = [mux[i + 1] for i, word in enumerate(mux) if word == "-i"]
        assert inputs[1:] == [
            f"{both.path}.audio1.system.mka", f"{both.path}.audio1.mic.mka",
        ]
        assert Path(final).read_bytes() == b"joined"
        assert not list(Path(final).parent.glob("*.mka"))
        assert both.backend.take_warning() is None

    def test_each_sound_is_lined_up_by_when_it_began(self, both):
        both.backend.start(both.rect, both.path)
        system, mic = both.backend._pieces[0].sounds
        piece = both.backend._pieces[0]
        # What ffmpeg says of its first sample, which wins over its progress.
        mic._input_start = piece.started_at + 0.25
        system._input_start = piece.started_at - 0.4

        both.backend.stop()

        (mux,) = both.run.muxes()
        graph = mux[mux.index("-filter_complex") + 1]
        at = mux.index(system.path)
        assert mux[at - 3:at] == ["-ss", "0.400", "-i"]
        assert "[2:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay=250|250" in graph
        assert "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,apad" in graph

    def test_every_piece_has_all_three_and_the_join_keeps_them(self, both):
        both.backend.start(both.rect, both.path)
        both.backend.pause()
        both.backend.resume()

        both.backend.stop()

        assert len(both.run.muxes()) == 2
        assert all("[mix]" in mux for mux in both.run.muxes())
        (join,) = both.run.joins()
        assert join[join.index("-map") + 1] == "0"

    def test_a_piece_whose_microphone_was_lost_has_silence_for_it(self, both):
        _mic_that(both, dies=True, pieces=(2,))
        both.backend.start(both.rect, both.path)
        both.backend.pause()
        both.backend.resume()

        both.backend.stop()

        heard, lost = both.run.muxes()
        assert "anullsrc=r=48000:cl=stereo" not in heard
        assert lost[lost.index("anullsrc=r=48000:cl=stereo") - 2] == "lavfi"
        assert _streams(lost) == ["0:v:0", "[mix]", "[b1]", "[b2]"]
        assert "part of this recording" in both.backend.take_warning()


class TestOneOfTheTwoLost:
    def test_a_microphone_that_heard_nothing_leaves_one_track(self, both):
        _mic_that(both, dies=True)
        both.backend.start(both.rect, both.path)

        both.backend.stop()

        (mux,) = both.run.muxes()
        assert "-filter_complex" not in mux
        assert mux[mux.index("-c") + 1] == "copy"
        assert f"{both.path}.audio1.system.mka" in mux
        assert both.backend.take_warning() == lost_sound.none_of(AUDIO_MIC)

    def test_so_does_one_that_would_not_start_and_it_is_said_why(self, both):
        _mic_that(both, fails=PermissionError("not allowed"))
        final = both.backend.start(both.rect, both.path)

        both.backend.stop()

        (mux,) = both.run.muxes()
        assert "-filter_complex" not in mux
        assert Path(final).exists()
        assert "not allowed" in both.backend.take_warning()

    def test_a_capture_that_ends_while_recording_is_said_once(self, both):
        _mic_that(both, dies=True)
        both.backend.start(both.rect, both.path)

        assert "sound stopped" in both.backend.take_warning()
        assert both.backend.take_warning() is None

    def test_the_computers_sound_lost_is_said_as_that(self, both):
        def popen(command, **kwargs):
            process = FakeAudioProcess(command)
            if _device(command) == MONITOR:
                Path(command[-1]).unlink()
                process.stdout = iter([])
            return process

        both.popen.side_effect = popen
        both.backend.start(both.rect, both.path)

        both.backend.stop()

        assert both.backend.take_warning() == lost_sound.none_of(AUDIO_SYSTEM)


class TestNothingIsLeftBehind:
    def test_a_discard_removes_both_sounds(self, both):
        both.backend.start(both.rect, both.path)
        both.backend.pause()
        both.backend.resume()

        both.backend.discard()

        assert list(Path(both.path).parent.iterdir()) == []

    def test_a_failed_stop_hands_over_both_sounds(self, both):
        both.backend.start(both.rect, both.path)
        both.shell.connections[-1].send_and_get_reply = lambda *a, **k: type(
            "Reply", (), {"body": (False,)}
        )()

        with pytest.raises(RecordingPartsError) as raised:
            both.backend.stop()

        assert raised.value.sound == [
            f"{both.path}.audio1.system.mka", f"{both.path}.audio1.mic.mka",
        ]
