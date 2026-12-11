"""What an export is, and how the system ffmpeg is told to make it."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QProcess, QRect, QSize
from PySide6.QtGui import QColor, QImage, QPainter

from player_support import (
    _a_current_ffmpeg,  # noqa: F401 - a fixture
    _mark,
    _picture,
    qapp,  # noqa: F401 - a fixture
)

from snipux.design import tokens
from snipux.player import TrimState
from snipux.player.export import (
    FfmpegExporter,
    estimate_size_mb,
    export_availability,
    export_frame,
    systemffmpeg,
)
from snipux.player.export.direct import export_copy
from snipux.player.export.ffmpeg.ink import ink_graph, ink_layers
from snipux.player.export.formats import EXPORT_UNAVAILABLE
from snipux.shapes import Blackout, Blur, Pixelate, Rectangle, Spotlight, render


class TestExportAvailabilityExplainsItself:
    """`ffmpeg` is passed explicitly throughout, never probed, so both
    worlds are covered whichever machine runs the suite -- the developer
    box has ffmpeg and a build machine may not, and a test that quietly
    exercises only one of them proves nothing about the other."""

    def test_a_system_ffmpeg_makes_every_format_reachable(self):
        assert export_availability(trimmed=False, ffmpeg=True) == {}
        assert export_availability(trimmed=True, ffmpeg=True) == {}

    def test_without_ffmpeg_gif_is_still_there(self):
        assert "gif" not in export_availability(trimmed=False, ffmpeg=False)
        assert "gif" not in export_availability(trimmed=True, ffmpeg=False)
        assert EXPORT_UNAVAILABLE["webm"]

    def test_without_ffmpeg_webm_survives_untrimmed_only(self):
        # Untrimmed it is a byte-for-byte copy and needs no encoder at all;
        # trimmed it would need the VP9 encoder Qt does not carry.
        assert "webm" not in export_availability(trimmed=False, ffmpeg=False)
        assert "webm" in export_availability(trimmed=True, ffmpeg=False)

    def test_mp4_and_a_still_frame_are_available_either_way(self):
        for ffmpeg in (True, False):
            for trimmed in (False, True):
                assert "mp4" not in export_availability(trimmed, ffmpeg=ffmpeg)
                assert "frame" not in export_availability(trimmed, ffmpeg=ffmpeg)


class TestTheFfmpegCommandsSayWhatTheyMean:
    """Built as argument lists and asserted as argument lists -- never as a
    joined string, which is how a quoting bug hides."""

    # Named, and asserted against `str(...)` rather than a "/in.webm"
    # literal, because a Path renders with the running platform's separator:
    # the same object is "/in.webm" on Linux and "\in.webm" on Windows. What
    # this class is checking is *which argument slot the source lands in*, not
    # how a path is spelled, so hard-coding one platform's spelling only
    # bought a red run on the other.
    SOURCE = Path("/in.webm")
    DEST = Path("/out.x")
    # Where it is written until it is whole; the suffix stays last, because
    # ffmpeg reads the container from it.
    PART = Path("/out.part.x")

    @staticmethod
    def _args(format_id, *, muted=False, start=2.6, end=22.8):
        exporter = FfmpegExporter(
            TestTheFfmpegCommandsSayWhatTheyMean.SOURCE,
            TestTheFfmpegCommandsSayWhatTheyMean.DEST,
            TrimState(duration=27.4, start=start, end=end),
            format_id,
            muted=muted,
            binary="/usr/bin/ffmpeg",
        )
        return exporter.arguments()

    def test_the_range_is_the_trim_not_the_whole_source(self):
        args = self._args("mp4")
        # A little before both ends: see TestTheCutLandsOnItsFrame.
        assert args[args.index("-ss") + 1] == "2.587"
        assert args[args.index("-t") + 1] == "20.200"

    def test_the_source_is_only_ever_an_input(self):
        # PRESERVE_ORIGINAL: the source appears after -i and nowhere else,
        # so no command can be one typo away from overwriting a recording.
        args = self._args("mp4")
        assert args[args.index("-i") + 1] == str(self.SOURCE)
        assert args.count(str(self.SOURCE)) == 1
        assert args[-1] == str(self.PART)

    def test_mp4_is_h264_in_a_layout_browsers_decode(self):
        args = self._args("mp4")
        assert "libx264" in args
        assert args[args.index("-pix_fmt") + 1] == "yuv420p"

    def test_muting_drops_the_track_rather_than_silencing_it(self):
        assert "-an" in self._args("mp4", muted=True)
        assert "-an" not in self._args("mp4", muted=False)
        assert "aac" in self._args("mp4", muted=False)

    def test_a_trimmed_webm_is_really_re_encoded(self):
        assert "libvpx-vp9" in self._args("webm")

    def test_only_dropping_the_sound_copies_the_video_as_it_is(self):
        # The whole of a WebM, into a WebM, minus its sound: every video
        # frame in the result is one the recording already has. Encoding
        # them again took as long as the clip and cost a generation.
        args = self._args("webm", muted=True, start=0.0, end=27.4)

        assert args[args.index("-c:v") + 1] == "copy"
        assert "libvpx-vp9" not in args
        assert "-an" in args
        # Nothing that only a re-encode can honour: a copy cut at -ss or -t
        # lands on a keyframe, not on the frame asked for, and a copied
        # stream cannot be given a new frame rate or a filter.
        for flag in ("-ss", "-t", "-r", "-fps_mode", "-vf"):
            assert flag not in args
        assert args[args.index("-i") + 1] == str(self.SOURCE)
        assert args[-1] == str(self.PART)

    def test_a_muted_trim_is_still_re_encoded(self):
        # A cut has to land on the frame it was made at, which a copy
        # cannot promise.
        args = self._args("webm", muted=True)

        assert "libvpx-vp9" in args
        assert "copy" not in args

    def test_a_change_of_container_is_still_re_encoded(self):
        args = self._args("mp4", muted=True, start=0.0, end=27.4)

        assert "libx264" in args
        assert "copy" not in args

    def test_a_copied_mp4_still_starts_playing_before_it_has_downloaded(self):
        args = FfmpegExporter(
            Path("/in.MP4"),
            self.DEST,
            TrimState(duration=27.4, start=0.0, end=27.4),
            "mp4",
            muted=True,
            binary="/usr/bin/ffmpeg",
        ).arguments()

        assert args[args.index("-c:v") + 1] == "copy"
        assert args[args.index("-movflags") + 1] == "+faststart"

    def test_gif_builds_its_own_palette(self):
        # A palette from this clip beats the fixed web palette by a wide
        # margin on the flat colour a screen recording is mostly made of.
        filters = self._args("gif")[self._args("gif").index("-vf") + 1]
        assert "palettegen" in filters and "paletteuse" in filters
        assert "-an" in self._args("gif")

    def test_a_format_ffmpeg_is_not_asked_to_handle_is_refused(self):
        # "frame" is a Qt path -- the pixels are already in memory.
        with pytest.raises(ValueError):
            self._args("frame")

    def test_progress_is_requested_in_a_parseable_form(self):
        args = self._args("mp4")
        assert args[args.index("-progress") + 1] == "pipe:1"


class TestWebmNeedsAnEncoderWheneverItIsNotACopy:
    def test_a_recording_that_is_not_a_webm_cannot_be_copied_into_one(self):
        # Untrimmed, but the file is an MP4: "copying" it wrote MP4 bytes
        # under a .webm name.
        unavailable = export_availability(
            trimmed=False, ffmpeg=False, webm_needs_encoding=True
        )
        assert "webm" in unavailable

    def test_an_untouched_webm_still_needs_nothing(self):
        unavailable = export_availability(
            trimmed=False, ffmpeg=False, webm_needs_encoding=False
        )
        assert "webm" not in unavailable

    def test_with_ffmpeg_it_is_always_reachable(self):
        assert export_availability(trimmed=True, ffmpeg=True, webm_needs_encoding=True) == {}


class TestSizeEstimatesFollowTheTrim:
    def test_an_estimate_scales_with_the_kept_duration(self):
        assert estimate_size_mb("mp4", 20.0) == pytest.approx(11.0)
        assert estimate_size_mb("mp4", 10.0) == pytest.approx(5.5)

    def test_a_still_has_a_fixed_estimate(self):
        # It is one frame; the trim length has nothing to do with it.
        assert estimate_size_mb("frame", 20.0) == estimate_size_mb("frame", 1.0)

    def test_gif_is_estimated_far_larger_than_mp4(self):
        # "Big above ~10 seconds" is a sentence; the figure is the answer.
        assert estimate_size_mb("gif", 20.0) > estimate_size_mb("mp4", 20.0) * 2


class TestExportsNeverTouchTheSource:
    def test_an_untrimmed_webm_is_copied_byte_for_byte(self, tmp_path):
        source = tmp_path / "recording.webm"
        source.write_bytes(b"not really a video, but bytes are bytes")
        destination = tmp_path / "copy.webm"

        export_copy(source, destination)

        assert destination.read_bytes() == source.read_bytes()
        assert source.exists()

    def test_a_still_frame_writes_a_real_png(self, tmp_path):
        image = QImage(64, 48, QImage.Format.Format_RGB32)
        image.fill(QColor("#c8d96a"))
        destination = tmp_path / "frame.png"

        export_frame(image, destination)

        # Read back rather than trusting the return: the point of this
        # export is a file another program can open.
        written = QImage(str(destination))
        assert written.size() == QSize(64, 48)
        assert written.pixelColor(10, 10) == QColor("#c8d96a")

    def test_exporting_a_frame_that_does_not_exist_says_so(self, tmp_path):
        with pytest.raises(ValueError):
            export_frame(QImage(), tmp_path / "nothing.png")


class TestTheFfmpegOutputIsAFileOtherPlayersUnderstand:
    @staticmethod
    def _args(fps=None, format_id="mp4"):
        kwargs = {} if fps is None else {"fps": fps}
        return FfmpegExporter(
            Path("/in.webm"),
            Path("/out.mp4"),
            TrimState(duration=27.4, start=2.6, end=22.8),
            format_id,
            muted=True,
            binary="/usr/bin/ffmpeg",
            **kwargs,
        ).arguments()

    def test_odd_dimensions_are_rounded_down_to_even(self):
        # A snip is whatever rectangle was dragged, and H.264 in yuv420p
        # cannot encode an odd width -- the first real recording tried here
        # was 983x680 and libx264 refused it outright.
        filters = self._args()[self._args().index("-vf") + 1]
        assert "trunc(iw/2)*2" in filters and "trunc(ih/2)*2" in filters

    def test_a_timebase_masquerading_as_a_frame_rate_is_replaced(self):
        # GNOME writes `r_frame_rate=1000/1`, which is a millisecond
        # timebase. Believed, it made ffmpeg duplicate 31 real frames into
        # 1,455 and stamp the file 1000fps.
        args = self._args(fps=1000)
        assert args[args.index("-r") + 1] == str(tokens.PLAYER_FPS)

    def test_a_plausible_source_rate_is_kept(self):
        args = self._args(fps=60)
        assert args[args.index("-r") + 1] == "60"

    def test_the_output_is_constant_rate(self):
        args = self._args()
        assert args[args.index("-fps_mode") + 1] == "cfr"

    @pytest.mark.parametrize(
        "said, flag",
        [
            ("ffmpeg version 4.4.2-0ubuntu0.22.04.1 Copyright (c)", "-vsync"),
            ("ffmpeg version 5.0.1 Copyright (c)", "-vsync"),
            ("ffmpeg version 5.1.6-0+deb12u1 Copyright (c)", "-fps_mode"),
            ("ffmpeg version n7.1 Copyright (c)", "-fps_mode"),
            ("ffmpeg version N-118193-g5f38c82536 Copyright (c)", "-fps_mode"),
            ("", "-fps_mode"),
        ],
    )
    def test_an_ffmpeg_too_old_for_fps_mode_is_asked_the_old_way(
        self, monkeypatch, said, flag
    ):
        # 4.4, which Ubuntu 22.04 ships, refuses `-fps_mode` and every MP4
        # and WebM export with it.
        monkeypatch.setattr(systemffmpeg, "ffmpeg_says_it_is", lambda binary: said)
        args = self._args()
        assert args[args.index(flag) + 1] == "cfr"
        assert len({"-vsync", "-fps_mode"} & set(args)) == 1

    def test_a_gif_is_never_wider_than_the_clip(self):
        filters = self._args(format_id="gif")
        assert "scale='min(640,iw)':-1" in filters[filters.index("-vf") + 1]

    def test_gif_sets_its_rate_in_the_filter_instead(self):
        args = self._args(format_id="gif")
        assert "-fps_mode" not in args
        assert "fps=15" in args[args.index("-vf") + 1]


class TestTheCutLandsOnItsFrame:
    @pytest.mark.parametrize("fps", [24.0, 30.0, 60.0])
    def test_the_seek_is_between_the_frame_before_and_the_first_kept(self, fps):
        for frame in (1, 31, 62, 100):
            args = TestTheCutLandsOnItsFrame.args(frame / fps, (frame + 10) / fps, fps)
            seek = float(args[args.index("-ss") + 1])
            cut = seek + float(args[args.index("-t") + 1])
            assert frame - 1 < seek * fps < frame
            assert frame + 9 < cut * fps < frame + 10

    def test_the_end_of_the_recording_is_not_cut_short(self):
        args = self.args(1.0, 10.0, 30.0)
        seek = float(args[args.index("-ss") + 1])
        assert seek + float(args[args.index("-t") + 1]) == pytest.approx(10.0, abs=0.002)

    @staticmethod
    def args(start, end, fps):
        return FfmpegExporter(
            Path("/in.webm"), Path("/out.mp4"),
            TrimState(duration=10.0, start=start, end=end), "mp4",
            muted=True, binary="/usr/bin/ffmpeg", fps=fps,
        ).arguments()


class TestAnFfmpegExportIsWholeOrAbsent:
    """What the process's signals turn into, with no process."""

    def _exporter(self, tmp_path):
        exporter = FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / "out.mp4",
            TrimState(duration=10.0, start=2.0, end=6.0), "mp4",
            muted=True, binary="/usr/bin/ffmpeg",
        )
        said = []
        exporter.finished.connect(lambda path: said.append(("finished", path)))
        exporter.failed.connect(lambda why: said.append(("failed", why)))
        return exporter, said

    def test_it_is_renamed_once_written(self, tmp_path):
        exporter, said = self._exporter(tmp_path)
        (tmp_path / "out.part.mp4").write_bytes(b"whole")

        exporter._on_finished(0, QProcess.ExitStatus.NormalExit)

        assert said == [("finished", str(tmp_path / "out.mp4"))]
        assert [path.name for path in tmp_path.iterdir()] == ["out.mp4"]

    def test_a_file_that_appeared_meanwhile_is_not_replaced(self, tmp_path):
        exporter, said = self._exporter(tmp_path)
        (tmp_path / "out.part.mp4").write_bytes(b"whole")
        (tmp_path / "out.mp4").write_bytes(b"somebody else's")

        exporter._on_finished(0, QProcess.ExitStatus.NormalExit)

        assert (tmp_path / "out.mp4").read_bytes() == b"somebody else's"
        assert said == [("finished", str(tmp_path / "out 2.mp4"))]

    @pytest.mark.parametrize(
        "code, status",
        [(1, QProcess.ExitStatus.NormalExit), (0, QProcess.ExitStatus.CrashExit)],
    )
    def test_a_failure_leaves_nothing_behind(self, tmp_path, code, status):
        exporter, said = self._exporter(tmp_path)
        (tmp_path / "out.part.mp4").write_bytes(b"half")

        exporter._on_finished(code, status)

        assert [kind for kind, _ in said] == ["failed"]
        assert list(tmp_path.iterdir()) == []

    def test_a_crash_is_reported_once(self, tmp_path):
        # QProcess says both: errorOccurred, then finished.
        exporter, said = self._exporter(tmp_path)

        exporter._on_error(QProcess.ProcessError.Crashed)
        exporter._on_finished(9, QProcess.ExitStatus.CrashExit)

        assert len(said) == 1

    def test_a_program_that_will_not_start_is_reported(self, tmp_path):
        exporter, said = self._exporter(tmp_path)

        exporter._on_error(QProcess.ProcessError.FailedToStart)

        assert said == [("failed", "ffmpeg could not be started")]

    def test_cancelling_says_nothing_and_leaves_nothing(self, tmp_path):
        exporter, said = self._exporter(tmp_path)
        (tmp_path / "out.part.mp4").write_bytes(b"half")

        exporter.cancel()
        exporter._on_finished(9, QProcess.ExitStatus.CrashExit)

        assert said == []
        assert list(tmp_path.iterdir()) == []


class TestInkForFfmpeg:
    SIZE = QSize(100, 60)

    def test_ink_is_one_picture_and_solid_covers_are_ink(self):
        (layer,) = ink_layers(
            [_mark(Rectangle), _mark(Blackout, (50, 10), (90, 40))], self.SIZE
        )

        ink = layer.picture
        assert ink.size() == self.SIZE
        assert ink.pixelColor(60, 20) == QColor(tokens.BLACKOUT_FILL)
        assert ink.pixelColor(95, 55).alpha() == 0

    def test_a_blur_is_between_the_ink_under_it_and_the_ink_over_it(self):
        blur = _mark(Blur)

        layers = ink_layers([_mark(Rectangle), blur, _mark(Rectangle)], self.SIZE)

        assert layers[0].picture is not None and layers[2].picture is not None
        assert (layers[1].mark, layers[1].rect) == (blur, QRect(10, 10, 30, 20))

    def test_a_blur_off_the_edge_is_cut_to_the_video(self):
        (layer,) = ink_layers([_mark(Blur, (-20, 40), (30, 90))], self.SIZE)
        assert layer.rect == QRect(0, 40, 30, 20)
        assert ink_layers([_mark(Blur, (200, 0), (300, 40))], self.SIZE) == []

    def test_two_spotlights_are_one_dim_with_two_holes(self):
        layers = ink_layers(
            [_mark(Spotlight, (0, 0), (20, 20)), _mark(Blur),
             _mark(Spotlight, (60, 0), (80, 20))],
            self.SIZE,
        )

        dim = layers[0].picture
        assert len(layers) == 2
        assert dim.pixelColor(5, 5).alpha() == dim.pixelColor(70, 5).alpha() == 0
        assert dim.pixelColor(40, 50).alpha() > 0

    def test_the_layers_are_what_a_still_would_be(self):
        # Without the sampling ones, which ffmpeg does: the rest laid over
        # a frame in turn is `render`'s own picture of it.
        marks = [_mark(Rectangle), _mark(Spotlight, (5, 5), (70, 50)), _mark(Blackout)]
        frame = _picture("#80a0c0")
        (layer,) = ink_layers(marks, self.SIZE)

        painter = QPainter(frame)
        painter.drawImage(0, 0, layer.picture)
        painter.end()

        want = render(_picture("#80a0c0"), marks)
        for x in range(0, 100, 7):
            for y in range(0, 60, 7):
                got, expected = frame.pixelColor(x, y), want.pixelColor(x, y)
                assert all(
                    abs(a - b) <= 2 for a, b in zip(got.getRgb(), expected.getRgb())
                ), (x, y)

    def test_the_graph_samples_as_the_screen_does(self):
        graph, out = ink_graph(ink_layers([_mark(Pixelate, strength=10)], self.SIZE))

        assert "crop=30:20:10:10" in graph and "scale=3:2:flags=area" in graph
        assert "scale=30:20:flags=neighbor" in graph
        assert "overlay=10:10:format=gbrp" + out in graph

    @pytest.mark.parametrize("format_id", ["mp4", "webm", "gif"])
    def test_the_command_reads_the_ink_and_keeps_the_trim(self, tmp_path, format_id):
        args = self._exporter(tmp_path, format_id).arguments()

        ink = args.index(str(tmp_path / "out.part.ink0.png"))
        assert args.index("-ss") < ink < args.index("-t")
        assert "-vf" not in args
        assert args[args.index("-filter_complex") + 1].endswith("[out]")
        assert args[args.index("-map") + 1] == "[out]"

    def _exporter(self, tmp_path, format_id="mp4"):
        exporter = FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / f"out.{format_id}",
            TrimState(duration=10.0, start=0.0, end=10.0), format_id,
            muted=False, binary="/usr/bin/ffmpeg",
            marks=[_mark(Rectangle)], size=self.SIZE,
        )
        exporter._write_ink()
        return exporter

    def test_an_untrimmed_clip_with_ink_is_not_copied(self, tmp_path):
        assert "copy" not in self._exporter(tmp_path).arguments()

    def test_the_ink_does_not_outlive_the_export(self, tmp_path):
        for end in ("_fail", "cancel"):
            exporter = self._exporter(tmp_path)
            assert [p.suffix for p in tmp_path.iterdir()] == [".png"]
            exporter._fail("stopped") if end == "_fail" else exporter.cancel()
            assert list(tmp_path.iterdir()) == [], end

        exporter = self._exporter(tmp_path)
        exporter._part.write_bytes(b"whole")
        exporter._on_finished(0, QProcess.ExitStatus.NormalExit)
        assert [p.name for p in tmp_path.iterdir()] == ["out.mp4"]

    def test_a_folder_that_takes_no_ink_is_a_failure(self, tmp_path):
        exporter = FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / "gone" / "out.mp4",
            TrimState(duration=10.0, start=0.0, end=10.0), "mp4",
            muted=False, binary="/usr/bin/ffmpeg",
            marks=[_mark(Rectangle)], size=self.SIZE,
        )
        said = []
        exporter.failed.connect(said.append)

        exporter.start()

        assert len(said) == 1 and exporter._process is None
