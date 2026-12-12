"""Every file a tool writes goes on Snipux's Recent list, as one the app
saves does, so the running Snipux shows it in its editor and recents."""

from __future__ import annotations

from pathlib import Path

from mcp_support import (  # noqa: F401 - qapp and two_screens are fixtures
    FakeRecorder, call, qapp, solid_picture, tools, two_screens,
)
from snipux import config
from snipux.recording import RecordingPartsError


def newest() -> Path:
    return config.load_recent_captures()[0]


def test_a_screenshot_is_listed(two_screens):
    call(tools(), "take_screenshot")

    assert newest() == next(config.load_save_folder().iterdir())


def test_one_saved_where_it_was_asked_to_go_is_listed_too(two_screens, tmp_path):
    call(tools(), "take_screenshot", save_path=str(tmp_path / "asked.png"))

    assert newest() == tmp_path / "asked.png"


def test_a_beautified_picture_is_listed(tmp_path):
    source = solid_picture(tmp_path / "shot.png")

    call(tools(), "beautify_image", path=str(source))

    assert newest() == tmp_path / "shot beautified.png"


def test_an_annotated_picture_is_listed(tmp_path):
    source = solid_picture(tmp_path / "shot.png")

    call(tools(), "annotate_image", path=str(source), marks=[{"type": "step", "x": 9, "y": 9}])

    assert newest() == tmp_path / "shot annotated.png"


def test_a_recording_is_listed_once_it_is_stopped(two_screens):
    recorder = FakeRecorder()
    box = tools(recorder=recorder)
    call(box, "start_recording")

    assert config.load_recent_captures() == []
    call(box, "stop_recording")

    assert newest() == Path(recorder.started[0][1])


def test_the_pieces_of_one_that_could_not_be_joined_are_listed(two_screens, tmp_path):
    parts = [str(tmp_path / "a.webm"), str(tmp_path / "b.webm")]
    box = tools(recorder=FakeRecorder(fail_stop=RecordingPartsError("ffmpeg failed", parts)))
    call(box, "start_recording")

    call(box, "stop_recording")

    assert config.load_recent_captures()[:2] == [Path(parts[1]), Path(parts[0])]


def test_a_failed_tool_lists_nothing(tmp_path):
    call(tools(), "beautify_image", path=str(tmp_path / "gone.png"))

    assert config.load_recent_captures() == []
