"""`snipux mcp` started with no screen: the tools that need one say so, and
what works on files still works."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QImage

from mcp_support import call, qapp, tools, two_screens, words_in  # noqa: F401 - fixtures
from snipux.mcp.tools.screenless import NO_SCREEN
from snipux.platform.linux.linux_platform import LinuxPlatform


def screenless():
    return tools(screen=False)


@pytest.mark.parametrize("name", ["list_screens", "list_windows", "take_screenshot",
                                  "start_recording", "record_screen", "read_text"])
def test_each_tool_that_needs_the_screen_says_there_is_none(name, two_screens):
    arguments = {"seconds": 3} if name == "record_screen" else {}

    result = call(screenless(), name, **arguments)

    assert result["isError"]
    assert words_in(result) == NO_SCREEN


def test_every_tool_is_still_listed():
    assert [spec["name"] for spec in screenless().specs()] == [
        spec["name"] for spec in tools().specs()
    ]


def test_a_picture_on_disk_is_still_worked_on(tmp_path):
    path = tmp_path / "picture.png"
    picture = QImage(120, 80, QImage.Format.Format_RGB32)
    picture.fill(QColor("white"))
    picture.save(str(path))

    result = call(screenless(), "beautify_image", path=str(path))

    assert not result["isError"]


def test_with_a_screen_the_tools_are_left_alone(two_screens):
    result = call(tools(), "list_screens")

    assert not result["isError"]


@pytest.mark.parametrize("environment, expected", [
    ({}, False),
    ({"DISPLAY": ":0"}, True),
    ({"WAYLAND_DISPLAY": "wayland-0"}, True),
])
def test_linux_has_a_screen_only_with_a_display(monkeypatch, environment, expected):
    for name in ("DISPLAY", "WAYLAND_DISPLAY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    assert LinuxPlatform().has_screen() is expected
