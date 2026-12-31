"""The video editor read into nodes for the page, and its answers done to it."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from player_support import (
    _a_current_ffmpeg,  # noqa: F401 - a fixture
    _picture,
    _recording,
    exporting,  # noqa: F401 - a fixture
    qapp,  # noqa: F401 - a fixture
    windows,  # noqa: F401 - a fixture
)
from snipux.player import PlayerWindow
from snipux.player.tracks.model import SoundTracks
from snipux.webui.mirror import Mirror


@pytest.fixture
def window(windows, tmp_path, exporting):
    window = windows(_recording(tmp_path, "clip.mp4"))
    window.playback.player.errorOccurred.disconnect()
    window.resize(1000, 700)
    window.show()
    window.state.duration = window.state.end = 10.0
    window.state.fps = 30.0
    window.canvas.set_frame(_picture(), 4.0)
    window.state.position = 4.0
    QApplication.processEvents()
    return window


@pytest.fixture
def mirror(window):
    return Mirror(window)


@pytest.fixture
def tracks(window):
    window.edit.tracks = SoundTracks(3, 10.0)
    window.rail.expect_audio()
    window.rail.set_tracks(window.edit.tracks)
    QApplication.processEvents()
    return window.edit.tracks


def _body(mirror) -> dict:
    return mirror.describe()["body"]


def _timeline(mirror) -> dict:
    return _body(mirror)["panel"]["timeline"]


def _transport(mirror) -> dict:
    return _body(mirror)["panel"]["transport"]


def _over(mirror, kind: str) -> dict:
    return next(node for node in _body(mirror)["canvas"]["children"] if node["kind"] == kind)


def _drag(mirror, clip, part: str, *through: float) -> None:
    rail = _timeline(mirror)["id"]
    mirror.act(rail, "take", [clip, part])
    for seconds in through:
        mirror.act(rail, "drag", seconds)
    mirror.act(rail, "drop", None)


class TestThePage:
    def test_only_the_picture_shows_through(self, window, mirror):
        _body(mirror)

        assert mirror.shown == [window.canvas]
        assert window.overlays.zoom_badge in mirror.unseen

    def test_without_a_file_it_offers_to_open_one(self, qapp):
        window = PlayerWindow(None)

        assert _body(Mirror(window))["kind"] == "empty"
        window.close()

    def test_the_playhead_moves_without_a_new_scene(self, window, mirror):
        before = mirror.describe()
        window.state.position = 5.0
        window._sync_transport()

        assert mirror.describe() == before
        assert mirror.lively[_timeline(mirror)["id"]] == {"position": 5.0}

    def test_the_divider_resizes_the_rows(self, window, tracks, mirror):
        divider, rows = _body(mirror)["divider"], window.panel.rows.height()
        for name, value in (("hold", None), ("drag", 20), ("drop", None)):
            mirror.act(divider["id"], name, value)
        QApplication.processEvents()

        assert window.panel.rows.height() == rows - 20


class TestTheTransport:
    def test_a_speed_is_picked(self, window, mirror):
        mirror.act(_transport(mirror)["id"], "speed", "2")

        assert _transport(mirror)["speed"] == "2" == window.playback.speed

    def test_more_starts_the_trim_at_the_playhead(self, window, mirror):
        mirror.act(_transport(mirror)["id"], "more", "in")

        assert window.state.start == 4.0

    def test_its_buttons_are_pressed(self, window, mirror):
        mirror.act(_transport(mirror)["effects"]["id"], "press", None)

        assert window.effects_ui.shelf_open
        assert _transport(mirror)["effects"]["on"]


class TestTheTimeline:
    def test_scrubbing_moves_the_playhead(self, window, mirror):
        mirror.act(_timeline(mirror)["id"], "seek", 7.5)

        assert window.state.position == 7.5

    def test_an_end_is_dragged(self, window, mirror):
        _drag(mirror, None, "end", 8.0, 6.0)

        assert (window.state.end, _timeline(mirror)["end"]) == (6.0, 6.0)

    def test_an_effect_keeps_its_name_while_it_is_dragged(self, window, mirror):
        window.effects.add("zoom", 2.0)
        clip = _timeline(mirror)["effects"][0]
        _drag(mirror, clip["id"], "move", clip["start"] + 1, clip["start"] + 3)

        moved = _timeline(mirror)["effects"][0]
        assert moved["id"] == clip["id"] == _timeline(mirror)["selected"]
        assert moved["start"] == pytest.approx(clip["start"] + 3, abs=0.05)

    def test_an_effect_is_made_longer_by_its_end(self, window, mirror):
        window.effects.add("zoom", 2.0)
        clip = _timeline(mirror)["effects"][0]
        _drag(mirror, clip["id"], "end", clip["end"] + 2)

        longer = _timeline(mirror)["effects"][0]
        assert longer["start"] == pytest.approx(clip["start"], abs=0.05)
        assert longer["end"] == pytest.approx(clip["end"] + 2, abs=0.05)

    def test_a_linked_sound_is_selected_and_stays(self, tracks, mirror):
        _drag(mirror, "mic", "move", 3.0)

        told = _timeline(mirror)
        assert told["selected"] == "mic"
        assert (told["sounds"][0]["start"], told["sounds"][0]["fixed"]) == (0.0, True)


class TestTheShelf:
    @pytest.fixture
    def shelf(self, window, mirror):
        window.effects_ui.open_shelf()
        return _over(mirror, "shelf")

    def test_a_press_adds_one_at_the_playhead(self, window, mirror, shelf):
        mirror.act(shelf["id"], "pick", "zoom")

        assert _timeline(mirror)["effects"][0]["start"] == pytest.approx(4.0, abs=0.05)

    def test_one_is_dropped_where_the_page_says(self, window, mirror, shelf):
        mirror.act(shelf["id"], "carry", ["zoom", 7.0])
        assert _timeline(mirror)["coming"]["label"]

        mirror.act(shelf["id"], "drop", ["zoom", 7.0])

        clip = _timeline(mirror)["effects"][0]
        assert (clip["start"] + clip["end"]) / 2 == pytest.approx(7.0, abs=0.1)

    def test_dropped_elsewhere_it_adds_nothing(self, window, mirror, shelf):
        mirror.act(shelf["id"], "drop", ["zoom", None])

        assert _timeline(mirror)["effects"] == []


class TestDrawing:
    @pytest.fixture
    def bar(self, window, mirror):
        window.toggle_drawing()
        window._bar.select_tool("rect")
        return _over(mirror, "drawBar")

    def test_a_tool_is_picked(self, window, mirror, bar):
        pen = next(tool for tool in bar["groups"][1] if tool["icon"] == "pen")
        mirror.act(pen["id"], "press", None)

        assert window._bar.active_tool == "pen"

    def test_a_family_opens_and_one_of_it_is_picked(self, window, mirror, bar):
        mirror.act(bar["id"], "menu", "shapes")
        rows = _over(mirror, "familyMenu")["rows"]
        mirror.act(rows[1]["id"], "press", None)

        assert [row["on"] for row in rows][:2] == [True, False]
        assert window._bar.active_tool == "ellipse"

    def test_the_style_is_changed_in_one_press(self, window, mirror, bar):
        mirror.act(bar["groups"][2][0]["id"], "press", None)
        choices = next(
            row for row in _over(mirror, "styleOptions")["rows"] if row["kind"] == "styleChoices"
        )
        mirror.act(choices["id"], "style", {"dash": "dotted"})

        assert window._bar._style_dot.style.dash == "dotted"


class TestTheFooter:
    def test_an_export_says_how_far_it_is(self, window, mirror):
        window.status.say("Exporting… 40%", ok=True, progress=40, can_stop=True)
        told = Mirror(window).node(window.status)

        assert (told["state"], told["progress"], told["text"]) == ("working", 40, "Exporting…")

        window._sync_chrome()

        assert Mirror(window).node(window.status)["state"] in ("done", "ready")

    def test_what_was_exported_is_said_with_its_folder(self, window, mirror):
        window.status.report("Saved to clip.mp4", ok=True, file=window.path)

        said = Mirror(window).node(window.status)["said"]

        assert said == {"times": 1, "text": "Saved to clip.mp4", "folder": True}

    def test_an_export_can_be_stopped_from_the_page(self, window, mirror):
        stopped = []
        window.status.stopClicked.connect(lambda: stopped.append(True))
        page = Mirror(window)

        page.act(page.node(window.status)["id"], "stop", None)

        assert stopped
