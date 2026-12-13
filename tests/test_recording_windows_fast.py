"""The fast Windows recorder's pure parts: which encoders, where to grab and
the exact ffmpeg command lines. Nothing here runs ffmpeg."""

from __future__ import annotations

import subprocess

import pytest
from PySide6.QtCore import QRectF

from snipux.platform.windows.dxgi_outputs import Output
from snipux.recording.windows.fast import encoders, probe
from snipux.recording.windows.fast.area import (
    Area, area_for, area_on_monitor, output_index, physical_corner,
)
from snipux.recording.windows.fast.command import (
    Grab, graph, record_command, ring_command, trial_command,
)
from snipux.recording.windows.fast.encoders import AMF, NVENC, QSV

ENCODERS_LISTING = """Encoders:
 V..... = Video
 ------
 V....D libx264              libx264 H.264 / AVC
 V....D h264_amf             AMD AMF H.264 Encoder (codec h264)
 V....D h264_nvenc           NVIDIA NVENC H.264 encoder (codec h264)
 V..... h264_qsv             H.264 / AVC (Intel Quick Sync Video acceleration)
"""

# Two 1920x1080 monitors at 100%, the second to the left of the first.
TWO_MONITORS = [Output(0, 0, 1920, 1080), Output(-1920, 0, 0, 1080)]


class TestEncoders:
    def test_listed_ones_come_in_trying_order(self):
        assert encoders.listed(ENCODERS_LISTING) == [NVENC, AMF, QSV]

    def test_software_x264_is_never_one(self):
        assert all(encoder.codec != "libx264" for encoder in encoders.ENCODERS)

    def test_an_ffmpeg_built_without_them_lists_none(self):
        assert encoders.listed(" V....D libx264  libx264 H.264\n") == []

    def test_a_filter_is_found_by_its_name_only(self):
        listing = " ... scale_d3d11       V->V       Scale video using Direct3D11\n"

        assert encoders.has_filter(listing, "scale_d3d11")
        assert not encoders.has_filter(listing, "scale")

    def test_quality_or_a_bitrate(self):
        assert NVENC.rate_arguments(0) == ["-preset", "p4", "-rc", "vbr", "-cq", "23"]
        assert QSV.rate_arguments(6000) == [
            "-b:v", "6000k", "-maxrate", "6000k", "-bufsize", "12000k",
        ]


class TestWhereToGrab:
    def test_a_region_at_100_percent_is_its_own_pixels(self):
        assert area_on_monitor(
            QRectF(100, 50, 640, 480), QRectF(0, 0, 1920, 1080), 1.0, (1920, 1080)
        ) == (100, 50, 640, 480)

    def test_125_percent_scales_from_the_monitors_corner(self):
        # A 2400x1350 panel at 125% is 1920x1080 logical.
        assert area_on_monitor(
            QRectF(100, 40, 800, 600), QRectF(0, 0, 1920, 1080), 1.25, (2400, 1350)
        ) == (125, 50, 1000, 750)

    def test_150_percent_keeps_the_sides_even(self):
        # 101 logical at 150% is 151.5 -> 152 wide by edges; 333 -> 500 tall.
        x, y, width, height = area_on_monitor(
            QRectF(11, 7, 101, 333), QRectF(0, 0, 2560, 1440), 1.5, (3840, 2160)
        )
        assert (x, y) == (16, 10)
        assert width % 2 == 0 and height % 2 == 0
        assert (width, height) == (152, 500)

    def test_a_second_monitor_left_of_the_first_at_negative_offsets(self):
        # At 125% the left monitor is 1536x864 logical, its corner at -1920.
        area = area_for(
            QRectF(-1920 + 100, 0 + 80, 400, 300), QRectF(-1920, 0, 1536, 864), 1.25,
            (-1920, 0), TWO_MONITORS,
        )

        assert area == Area(output=1, x=125, y=100, width=500, height=374)

    def test_a_region_over_the_edge_is_kept_inside_the_monitor(self):
        assert area_on_monitor(
            QRectF(1800, 1000, 400, 300), QRectF(0, 0, 1920, 1080), 1.0, (1920, 1080)
        ) == (1800, 1000, 120, 80)

    def test_the_whole_monitor_needs_no_offsets(self):
        area = area_for(
            QRectF(0, 0, 1920, 1080), QRectF(0, 0, 1920, 1080), 1.0, (0, 0), TWO_MONITORS
        )

        assert area == Area(0, 0, 0, 1920, 1080, whole=True)

    def test_a_monitor_dxgi_does_not_list_is_refused(self):
        with pytest.raises(RuntimeError, match="no DXGI output"):
            area_for(QRectF(0, 0, 10, 10), QRectF(3840, 0, 1920, 1080), 1.0,
                     (3840, 0), TWO_MONITORS)

    def test_outputs_are_matched_by_their_corner(self):
        assert output_index(TWO_MONITORS, (-1920, 0)) == 1
        assert output_index(TWO_MONITORS, (5, 5)) is None

    def test_the_physical_corner_is_win32s_where_it_pairs_the_screen(self):
        logical = QRectF(1920, 0, 1280, 720)
        mapping = [(QRectF(0, 0, 1920, 1080), QRectF(0, 0, 1920, 1080), 1.0),
                   (QRectF(1920, 0, 1920, 1080), logical, 1.5)]

        assert physical_corner(logical, mapping) == (1920, 0)
        assert physical_corner(QRectF(7, 8, 10, 10), []) == (7, 8)


REGION = Area(output=1, x=125, y=100, width=500, height=374)
MONITOR = Area(output=0, x=0, y=0, width=1920, height=1080, whole=True)


class TestCommands:
    def test_a_region_on_nvidia_at_60_with_the_cursor(self):
        command = record_command(
            "ffmpeg", Grab(REGION, 60, True), NVENC, "out.mp4", "progress.txt"
        )

        assert command == [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostats", "-y",
            "-progress", "progress.txt", "-stats_period", "0.1",
            "-filter_complex",
            "ddagrab=output_idx=1:framerate=60:draw_mouse=1"
            ":video_size=500x374:offset_x=125:offset_y=100",
            "-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "23",
            "-g", "120", "-fps_mode", "cfr", "-r", "60", "-an",
            "out.mp4",
        ]

    def test_a_whole_monitor_on_amd_at_30_without_the_cursor(self):
        assert graph(Grab(MONITOR, 30, False), AMF) == (
            "ddagrab=output_idx=0:framerate=30:draw_mouse=0"
        )
        command = record_command("ffmpeg", Grab(MONITOR, 30, False), AMF, "o.mp4", "p.txt")
        assert command[command.index("-c:v"):command.index("-g")] == [
            "-c:v", "h264_amf", "-quality", "balanced", "-rc", "cqp",
            "-qp_i", "22", "-qp_p", "24",
        ]

    def test_intel_maps_to_qsv_and_converts_on_the_card(self):
        assert graph(Grab(MONITOR, 144, True), QSV) == (
            "ddagrab=output_idx=0:framerate=144:draw_mouse=1,"
            "hwmap=derive_device=qsv,format=qsv,vpp_qsv=format=nv12"
        )

    def test_a_smaller_size_scales_on_the_card(self):
        grab = Grab(MONITOR, 30, True, size=(1280, 720), video_kbps=2667)

        assert graph(grab, NVENC).endswith(",scale_d3d11=width=1280:height=720")
        assert graph(Grab(MONITOR, 30, True, size=(1920, 1080)), NVENC).count(",") == 0

    def test_the_replay_ring(self):
        grab = Grab(MONITOR, 60, False, video_kbps=9000)

        command = ring_command(
            "ffmpeg", grab, NVENC, "take-0001-%05d.mp4", "take-0001.csv", "p.txt", 20
        )

        assert command[command.index("-c:v"):] == [
            "-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr",
            "-b:v", "9000k", "-maxrate", "9000k", "-bufsize", "18000k",
            "-g", "120", "-fps_mode", "cfr", "-r", "60", "-an",
            "-f", "segment", "-segment_time", "20", "-segment_format", "mp4",
            "-reset_timestamps", "1", "-segment_list", "take-0001.csv",
            "-segment_list_type", "csv", "take-0001-%05d.mp4",
        ]

    def test_the_trial_is_a_few_frames_thrown_away(self):
        assert trial_command("ffmpeg", QSV) == [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-filter_complex",
            "ddagrab=output_idx=0:framerate=30:draw_mouse=0,"
            "hwmap=derive_device=qsv,format=qsv,vpp_qsv=format=nv12",
            "-frames:v", "5", "-c:v", "h264_qsv", "-global_quality", "24",
            "-f", "null", "-",
        ]

    def test_ffmpeg_is_never_told_to_ignore_stdin_while_recording(self):
        # `q` on stdin is how it is stopped with its file finished.
        assert "-nostdin" not in record_command(
            "ffmpeg", Grab(MONITOR, 30, True), NVENC, "o.mp4", "p.txt"
        )


class _Ran:
    def __init__(self, failing=(), listing=ENCODERS_LISTING, filters=""):
        self.failing = set(failing)
        self.listing = listing
        self.filters = filters
        self.commands = []

    def __call__(self, command, timeout):
        self.commands.append(command)
        if "-encoders" in command:
            return subprocess.CompletedProcess(command, 0, self.listing, "")
        if "-filters" in command:
            return subprocess.CompletedProcess(command, 0, self.filters, "")
        codec = command[command.index("-c:v") + 1]
        code = 1 if codec in self.failing else 0
        return subprocess.CompletedProcess(command, code, "", "No device")


class TestProbe:
    def test_each_listed_encoder_is_tried_in_order_and_failures_skipped(self):
        ran = _Ran(failing={"h264_nvenc"}, filters=" .. scale_d3d11  V->V  Scale\n")

        found = probe.find(lambda: "ffmpeg", ran)

        tried = [c[c.index("-c:v") + 1] for c in ran.commands if "-c:v" in c]
        assert tried == ["h264_nvenc", "h264_amf", "h264_qsv"]
        assert found == probe.Found("ffmpeg", (AMF, QSV), scales=True)
        assert found.usable

    def test_no_ffmpeg_is_no_fast_recorder(self):
        assert probe.find(lambda: None, _Ran()) == probe.Found(None)
        assert not probe.Found(None).usable

    def test_an_ffmpeg_whose_encoders_all_fail_is_not_usable(self):
        found = probe.find(lambda: "ffmpeg", _Ran(failing={"h264_nvenc", "h264_amf", "h264_qsv"}))

        assert found == probe.Found("ffmpeg") and not found.usable

    def test_an_ffmpeg_that_will_not_answer_is_not_usable(self):
        def broken(command, timeout):
            raise OSError("not a program")

        assert not probe.find(lambda: "ffmpeg", broken).usable

    def test_it_answers_once_in_the_background(self):
        calls = []

        def finder():
            calls.append(1)
            return probe.Found("ffmpeg", (NVENC,))

        probe.start(finder)
        probe.start(finder)

        assert probe.result(5) == probe.Found("ffmpeg", (NVENC,))
        assert calls == [1]

    def test_a_finder_that_raises_still_answers(self):
        def finder():
            raise ValueError("boom")

        probe.start(finder)

        assert probe.result(5) == probe.Found(None)
