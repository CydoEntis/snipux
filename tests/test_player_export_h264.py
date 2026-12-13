"""Which software H.264 an MP4 export is written with: x264 where the ffmpeg
has it, else OpenH264, which is all the LGPL build snipux carries has."""

from __future__ import annotations

from pathlib import Path

import pytest

from snipux import ffmpeg
from snipux.player import TrimState
from snipux.player.export import FfmpegExporter, systemffmpeg

DISTRIBUTIONS = """Encoders:
 V....D libx264              libx264 H.264 / AVC
 V....D libopenh264          OpenH264 H.264
 V....D libvpx-vp9           libvpx VP9 (codec vp9)
 V....D gif                  GIF (Graphics Interchange Format)
"""
CARRIED = DISTRIBUTIONS.replace(" V....D libx264              libx264 H.264 / AVC\n", "")


@pytest.fixture
def answering(monkeypatch):
    """An ffmpeg at `/ff` whose `-encoders` says `listing[0]`."""
    listing = [DISTRIBUTIONS]
    monkeypatch.setattr(systemffmpeg, "_asked",
                        lambda binary, question: listing[0] if question == "-encoders" else "")
    monkeypatch.setattr(ffmpeg, "find_binary", lambda: "/ff")
    return listing


def _mp4(binary="/ff"):
    return FfmpegExporter(
        Path("/in.webm"), Path("/out.mp4"), TrimState(duration=10.0, start=1.0, end=9.0),
        "mp4", muted=False, binary=binary,
    ).arguments()


def test_the_carried_build_is_enough_to_export_with(answering):
    answering[0] = CARRIED

    assert systemffmpeg.system_ffmpeg() == "/ff"


def test_an_ffmpeg_with_no_software_h264_is_not(answering):
    answering[0] = CARRIED.replace("libopenh264", "libfoo")

    assert systemffmpeg.system_ffmpeg() is None


def test_x264_is_preferred_where_there_is_both(answering):
    assert systemffmpeg.h264_encoder("/ff") == "libx264"
    assert _mp4()[_mp4().index("-c:v") + 1] == "libx264"


def test_openh264_is_used_where_x264_is_not(answering):
    answering[0] = CARRIED

    args = _mp4()

    assert args[args.index("-c:v") + 1] == "libopenh264"
    assert "-crf" not in args
    assert args[args.index("-rc_mode") + 1] == "quality"


def test_either_way_it_is_a_layout_every_browser_plays(answering):
    for listing in (DISTRIBUTIONS, CARRIED):
        answering[0] = listing
        systemffmpeg._encoders.cache_clear()

        args = _mp4()

        assert args[args.index("-pix_fmt") + 1] == "yuv420p"
        assert "+faststart" in args


def test_an_ffmpeg_that_cannot_say_is_taken_for_x264():
    # conftest's: an ffmpeg that does not answer, as one that is not there.
    assert systemffmpeg.h264_encoder("/nowhere/ffmpeg") == "libx264"
