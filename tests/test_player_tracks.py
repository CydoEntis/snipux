"""The recording's sound as separate tracks: which a file has, what can be
done to each, and what an export makes of them."""

from __future__ import annotations

import struct
from array import array
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from player_support import (
    _a_current_ffmpeg,  # noqa: F401 - a fixture
    _FakeExporter,
    _picture,
    _recording,
    exporting,  # noqa: F401 - a fixture
    qapp,  # noqa: F401 - a fixture
    windows,  # noqa: F401 - a fixture
)

from snipux.player import TrimState
from snipux.player.export import FfmpegExporter
from snipux.player.rail import metrics
from snipux.player.tracks import SoundTracks, audio_track_count
from snipux.player.tracks.mix import mix_graph
from snipux.player.tracks.waveforms import arguments, bucketed


def _box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(body), kind) + body


def _track(handler: bytes) -> bytes:
    return _box(b"trak", _box(b"mdia", _box(b"hdlr", b"\0" * 8 + handler + b"\0" * 12)))


def _mp4(folder: Path, *handlers: bytes) -> Path:
    path = folder / "recording.mp4"
    path.write_bytes(
        _box(b"ftyp", b"isom" + b"\0" * 8)
        + _box(b"moov", b"".join(_track(h) for h in handlers))
        + _box(b"mdat", b"x" * 40)
    )
    return path


class TestWhichTracksAFileHas:
    def test_each_audio_track_is_counted_and_the_picture_is_not(self, tmp_path):
        path = _mp4(tmp_path, b"vide", b"soun", b"soun", b"soun")

        assert audio_track_count(path) == 3

    def test_a_file_with_no_sound_has_none(self, tmp_path):
        assert audio_track_count(_mp4(tmp_path, b"vide")) == 0

    def test_a_file_that_is_not_an_mp4_has_none(self, tmp_path):
        path = tmp_path / "recording.webm"
        path.write_bytes(b"\x1aE\xdf\xa3 not a box at all")

        assert audio_track_count(path) == 0
        assert audio_track_count(tmp_path / "missing.mp4") == 0

    def test_a_box_larger_than_four_gigabytes_is_walked_past(self, tmp_path):
        big = struct.pack(">I4sQ", 1, b"free", 16 + 4) + b"\0" * 4
        path = tmp_path / "recording.mp4"
        path.write_bytes(big + _box(b"moov", _track(b"soun")))

        assert audio_track_count(path) == 1


class TestSplittingOneOff:
    def test_three_tracks_are_the_mix_the_computer_and_the_microphone(self):
        tracks = SoundTracks(3, 10.0)

        assert [t.kind for t in tracks] == ["mic", "system"]
        # The file's order, not the timeline's: the mix is first.
        assert tracks.of("system").stream == 1
        assert tracks.of("mic").stream == 2

    @pytest.mark.parametrize("count", [0, 1, 2, 4])
    def test_any_other_layout_cannot_be_split(self, count):
        assert not SoundTracks(count, 10.0)

    def test_nothing_is_changed_until_one_is_split(self):
        tracks = SoundTracks(3, 10.0)

        assert not tracks.edited
        tracks.split(tracks.of("mic"))
        assert tracks.edited

    def test_the_sounds_start_at_the_volumes_the_handoff_gives_them(self):
        tracks = SoundTracks(3, 10.0)
        tracks.split(tracks.of("mic"))
        tracks.split(tracks.of("system"))

        assert (tracks.of("mic").volume, tracks.of("system").volume) == (100, 70)

    def test_linking_again_puts_it_back_as_it_was(self):
        tracks = SoundTracks(3, 10.0)
        mic = tracks.of("mic")
        tracks.split(mic)
        tracks.slide(mic, 2.0)
        tracks.trim(mic, end=6.0)

        tracks.link(mic)

        assert (mic.linked, mic.volume, mic.shift, mic.start, mic.end) == (True, 100, 0.0, 0.0, 10.0)
        assert not tracks.edited

    def test_muting_or_removing_one_is_an_edit_too(self):
        tracks = SoundTracks(3, 10.0)
        tracks.of("mic").muted = True

        assert tracks.edited

    def test_sliding_stays_inside_the_recording(self):
        tracks = SoundTracks(3, 10.0)
        mic = tracks.of("mic")
        tracks.split(mic)
        tracks.trim(mic, start=2.0, end=6.0)

        tracks.slide(mic, 20.0)
        assert (mic.start, mic.end) == (6.0, 10.0)
        tracks.slide(mic, -20.0)
        assert (mic.start, mic.end) == (0.0, 4.0)

    def test_an_end_never_passes_the_other_nor_the_audio_it_has(self):
        tracks = SoundTracks(3, 10.0)
        mic = tracks.of("mic")
        tracks.split(mic)
        tracks.slide(mic, 0.0)
        mic.shift = 2.0
        mic.start, mic.end = 2.0, 10.0

        tracks.trim(mic, start=0.0)
        assert mic.start == 2.0                 # its audio begins at 2s
        tracks.trim(mic, end=1.0)
        assert mic.end == pytest.approx(mic.start + 0.1)


class TestTheMixItMakes:
    def test_linked_tracks_are_mixed_at_their_own_volume(self):
        tracks = SoundTracks(3, 10.0)

        graph, label = mix_graph(list(tracks), 0.0, 10.0)

        assert label == "[mixed]"
        assert "[0:a:2]" in graph and "[0:a:1]" in graph
        assert "amix=inputs=2" in graph
        assert "volume=" in graph.split("amix")[1]      # the loudness put back
        assert "atrim" not in graph

    def test_a_split_one_is_trimmed_placed_and_set_to_its_volume(self):
        tracks = SoundTracks(3, 10.0)
        system = tracks.of("system")
        tracks.split(system)
        system.shift = 1.0
        system.start, system.end = 2.0, 6.0

        graph, _label = mix_graph([system], 0.0, 10.0)

        assert "[0:a:1]" in graph
        assert "atrim=1.0000:5.0000" in graph           # its audio at t - shift
        assert "adelay=2000|2000" in graph              # back to where it is
        assert "volume=0.70" in graph
        assert "amix" not in graph                      # a single sound

    def test_times_are_counted_from_the_seek_ffmpeg_has_made(self):
        tracks = SoundTracks(3, 10.0)
        mic = tracks.of("mic")
        tracks.split(mic)
        mic.start, mic.end = 3.0, 8.0

        graph, _label = mix_graph([mic], 2.0, 6.0)

        assert "atrim=1.0000:6.0000" in graph
        assert "adelay=1000|1000" in graph

    def test_audio_that_starts_late_is_silence_until_it_does(self):
        tracks = SoundTracks(3, 10.0)
        mic = tracks.of("mic")
        tracks.split(mic)
        mic.shift, mic.start, mic.end = 3.0, 3.0, 10.0

        graph, _label = mix_graph([mic], 5.0, 5.0)

        # Its audio begins 3s on from the seek, with nothing before: what it
        # had ahead of the seek is not in the stream.
        assert "atrim=0.0000:2.0000" in graph
        assert "adelay=3000|3000" in graph

    def test_nothing_heard_is_no_mix(self):
        tracks = SoundTracks(3, 10.0)
        tracks.of("mic").muted = True
        tracks.of("system").deleted = True

        assert mix_graph(list(tracks), 0.0, 10.0) is None

    def test_a_muted_one_is_left_out(self):
        tracks = SoundTracks(3, 10.0)
        tracks.of("mic").muted = True

        graph, _label = mix_graph(list(tracks), 0.0, 10.0)

        assert "[0:a:2]" not in graph and "amix" not in graph


class TestTheExportKeepsTheMix:
    @staticmethod
    def _args(format_id="mp4", *, tracks=None, state=None, muted=False):
        return FfmpegExporter(
            Path("/in.mp4"), Path("/out.mp4"),
            state or TrimState(duration=10.0, start=0.0, end=10.0, fps=30.0),
            format_id, muted=muted, binary="/usr/bin/ffmpeg", fps=30.0, tracks=tracks,
        ).arguments()

    @staticmethod
    def _edited():
        tracks = SoundTracks(3, 10.0)
        tracks.of("mic").muted = True
        return list(tracks)

    def test_unedited_tracks_leave_the_files_own_sound_alone(self):
        args = self._args()

        assert "-filter_complex" not in args
        assert "[mixed]" not in " ".join(args)

    def test_an_edited_mix_is_what_is_written(self):
        args = self._args(tracks=self._edited())

        graph = args[args.index("-filter_complex") + 1]
        assert "[0:a:1]" in graph
        assert args[args.index("-map", args.index("[out]") + 1) + 1] == "[mixed]"

    def test_the_whole_clip_is_not_copied_when_the_sound_has_changed(self):
        args = self._args(tracks=self._edited())

        assert "copy" not in args
        assert "libx264" in args

    def test_what_is_cut_goes_on_from_the_mix(self):
        state = TrimState(duration=10.0, start=0.0, end=10.0, fps=30.0, cuts=[(2.0, 4.0)])

        args = self._args(tracks=self._edited(), state=state)

        graph = args[args.index("-filter_complex") + 1]
        assert "[mixed]aresample" in graph and "[sound]" in graph
        assert "[0:a]" not in graph

    def test_the_sound_alone_is_the_mix_too(self):
        args = self._args("m4a", tracks=self._edited())

        assert "-vn" in args
        assert args[args.index("-map") + 1] == "[mixed]"

    def test_every_sound_taken_out_leaves_none(self):
        tracks = SoundTracks(3, 10.0)
        for track in tracks:
            track.deleted = True

        assert "-an" in self._args(tracks=list(tracks))

    def test_a_gif_has_no_sound_to_mix(self):
        args = self._args("gif", tracks=self._edited())

        assert "[0:a:1]" not in " ".join(args)


class TestEachSoundsWaveform:
    def test_it_asks_ffmpeg_for_one_track_as_plain_samples(self):
        tracks = SoundTracks(3, 10.0)

        args = arguments(Path("/in.mp4"), tracks.of("system"))

        assert args[args.index("-map") + 1] == "0:a:1"
        assert args[-3:] == ["-f", "f32le", "-"]

    def test_samples_fold_into_peaks_against_the_loudest(self):
        raw = array("f", [0.1] * 4 + [-0.4] * 4).tobytes()

        assert bucketed(raw, 2) == pytest.approx([0.25, 1.0])

    def test_silence_or_nothing_has_no_peaks(self):
        assert bucketed(array("f", [0.0] * 8).tobytes(), 2) == []
        assert bucketed(b"", 2) == []
        assert bucketed(b"123", 2) == []


@pytest.fixture
def window(windows, tmp_path, exporting):
    window = windows(_recording(tmp_path, "clip.mp4"))
    window.playback.player.errorOccurred.disconnect()
    window.resize(1000, 700)
    window.show()
    window.state.duration = window.state.end = 10.0
    window.state.fps = 30.0
    window.canvas.set_frame(_picture(), 4.0)
    window.edit.tracks = SoundTracks(3, 10.0)
    window.rail.expect_audio()
    window.rail.set_tracks(window.edit.tracks)
    QApplication.processEvents()
    return window


class TestOnTheTimeline:
    def test_each_sound_has_a_row_and_a_name(self, window):
        assert window.rail.geo.audio_rows == 2
        assert [t.kind for t in window.rail.sounds.ordered()] == ["mic", "system"]
        assert window.rail.height() >= metrics.AUDIO_TOP + metrics.AUDIO_STEP + metrics.AUDIO_H

    def test_it_paints_with_and_without_a_waveform(self, window):
        window.rail.set_track_peaks("mic", [0.2, 1.0, 0.5])

        assert not window.rail.grab().isNull()

    def test_the_link_button_splits_a_sound_off_and_links_it_again(self, window):
        mic = window.edit.tracks.of("mic")

        window.panel.headers.linkClicked.emit("mic")
        assert not mic.linked and window.edit.saved is False
        window.panel.headers.linkClicked.emit("mic")
        assert mic.linked

    def test_its_mute_button_is_for_that_sound_alone(self, window):
        window.panel.headers.muteClicked.emit("system")

        assert window.edit.tracks.of("system").muted
        assert not window.edit.tracks.of("mic").muted
        assert not window.edit.muted

    def test_a_press_on_a_split_clip_selects_it_and_dragging_slides_it(self, window):
        tracks = window.edit.tracks
        mic = tracks.of("mic")
        tracks.split(mic)
        tracks.trim(mic, start=0.0, end=5.0)
        rail = window.rail
        editing = window.tracks_ui.editing
        row = rail.geo.audio_row(0)
        x = rail.geo.x_for(2.5)

        hit = rail.sounds.at(QPointF(x, row.center().y()))
        assert hit == (mic, "move")
        editing.begin_drag(mic, "move", 2.5)
        editing.drag(4.0)
        editing.end_drag()

        assert editing.selected is mic
        assert (mic.start, mic.end) == (1.5, 6.5)

    def test_its_ends_trim_it(self, window):
        mic = window.edit.tracks.of("mic")
        window.edit.tracks.split(mic)
        editing = window.tracks_ui.editing

        editing.begin_drag(mic, "out", 10.0)
        editing.drag(7.0)
        editing.begin_drag(mic, "in", 0.0)
        editing.drag(2.0)

        assert (mic.start, mic.end) == (2.0, 7.0)

    def test_a_linked_one_is_selected_but_does_not_move(self, window):
        mic = window.edit.tracks.of("mic")
        row = window.rail.geo.audio_row(0)

        assert window.rail.sounds.at(QPointF(100, row.center().y())) == (mic, "select")

    def test_the_bar_shows_the_volume_of_one_that_is_split(self, window):
        mic = window.edit.tracks.of("mic")
        editing = window.tracks_ui.editing
        window.edit.tracks.split(mic)
        editing.select(mic)
        bar = window.panel.track_bar

        assert bar.isVisibleTo(window) and bar.slider.value() == 100
        bar.slider.setValue(130)

        assert mic.volume == 130

    def test_linked_it_has_no_volume_to_set(self, window):
        mic = window.edit.tracks.of("mic")
        window.tracks_ui.editing.select(mic)

        assert not window.panel.track_bar.slider.isVisibleTo(window)

    def test_removing_and_restoring(self, window):
        mic = window.edit.tracks.of("mic")
        window.tracks_ui.editing.select(mic)
        bar = window.panel.track_bar

        bar.delete_button.click()
        assert mic.deleted and bar.delete_button.text() == "Restore"
        bar.delete_button.click()
        assert not mic.deleted

    def test_selecting_an_effect_lets_go_of_the_sound(self, window):
        mic = window.edit.tracks.of("mic")
        window.tracks_ui.editing.select(mic)

        window.effects.add("speed")

        assert window.tracks_ui.editing.selected is None
        assert not window.panel.track_bar.isVisibleTo(window)

    def test_a_new_recording_starts_with_none_of_it(self, window, tmp_path):
        window.tracks_ui.editing.select(window.edit.tracks.of("mic"))

        window.edit.open(_recording(tmp_path, "other.mp4"))
        window.tracks_ui.reset()

        assert not window.edit.tracks
        assert window.tracks_ui.editing.selected is None


class TestWhatTheExportIsOf:
    def test_an_edited_sound_is_what_the_window_writes(self, window):
        window.edit.tracks.of("mic").muted = True

        window.exporting.run()

        made = _FakeExporter.made[-1]
        assert [t.kind for t in made.tracks] == ["mic", "system"]

    def test_unedited_it_hands_over_nothing(self, window):
        window.edit.trim.start = 1.0

        window.exporting.run()

        assert _FakeExporter.made[-1].tracks is None

    def test_an_edit_to_the_sound_alone_is_not_already_the_recording(self, window):
        assert window.edit.is_the_recording_already("mp4")
        window.edit.tracks.of("mic").muted = True

        assert not window.edit.is_the_recording_already("mp4")

    def test_one_sound_is_written_alone_under_its_own_name(self, window):
        mic = window.edit.tracks.of("mic")
        window.edit.tracks.split(mic)

        window.playback.has_sound = lambda: True

        window.exporting.export_track(mic)

        made = _FakeExporter.made[-1]
        assert made.format_id == "m4a"
        assert made.destination.name.endswith("(mic).m4a")
        assert [t.kind for t in made.tracks] == ["mic"]
