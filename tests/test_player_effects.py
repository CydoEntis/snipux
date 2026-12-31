"""The effects on the timeline: adding them from the shelf or its row, moving
and removing them, slow motion, and the sound alone."""

from __future__ import annotations

from array import array

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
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

from snipux.player.effects import adding
from snipux.player.export import FfmpegExporter
from snipux.player.export.mp4.faster import GRAIN, kept_sound
from snipux.player.rail import metrics
from snipux.player.speed import SLOW, Stretch
from snipux.shapes import Blur, CloseUp


def _state(duration=10.0, **more):
    return TrimState(duration=duration, start=0.0, end=duration, fps=30.0, **more)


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


class TestWhereANewOneGoes:
    def test_from_the_playhead_for_its_own_length(self):
        assert adding.new_span(_state(), "speed", 4.0, centred=False) == (4.0, 6.0)

    def test_dropped_it_is_round_where_it_was_dropped(self):
        assert adding.new_span(_state(), "speed", 4.0, centred=True) == (3.0, 5.0)

    def test_never_more_than_a_third_of_a_short_clip(self):
        start, end = adding.new_span(_state(2.0), "hide", 0.0, centred=False)

        assert end - start == pytest.approx(0.6)

    def test_inside_what_the_trim_keeps(self):
        state = _state()
        state.end = 5.0

        assert adding.new_span(state, "speed", 4.5, centred=False) == (3.0, 5.0)


class TestAdding:
    def test_a_cut(self, window):
        window.effects.add("cut")

        assert window.state.cuts == [pytest.approx((4.0, 5.2))]
        assert window.effects.selected.kind == "cut"

    @pytest.mark.parametrize("kind, times", [("speed", 2), ("slow", SLOW)])
    def test_a_change_of_speed(self, window, kind, times):
        window.effects.add(kind)

        assert window.state.stretches == [Stretch(4.0, 6.0, times)]
        assert window.effects.selected.kind == kind

    @pytest.mark.parametrize("kind, mark", [("zoom", CloseUp), ("hide", Blur)])
    def test_one_that_is_a_mark_on_the_picture(self, window, kind, mark):
        window.effects.add(kind)

        assert isinstance(window.canvas.selected, mark)
        assert window.effects.selected.kind == kind
        assert window.effects.count == 1

    def test_slow_motion_makes_the_clip_longer(self, window):
        window.effects.add("slow")

        assert window.state.length == pytest.approx(12.0)

    def test_undo_takes_it_off(self, window):
        window.effects.add("cut")

        QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)

        assert window.state.cuts == [] and window.effects.selected is None


class TestTheShelf:
    def test_the_button_opens_and_closes_it(self, window):
        window.transport.effects_toggled.emit()
        assert window.overlays.shelf.isVisible()

        window.transport.effects_toggled.emit()
        assert not window.overlays.shelf.isVisible()

    def test_the_plus_on_its_row_opens_it_and_escape_closes_it(self, window):
        window.panel.headers.add_button.clicked.emit()
        assert window.overlays.shelf.isVisible()

        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert not window.overlays.shelf.isVisible() and window.isVisible()

    def test_a_card_clicked_adds_at_the_playhead(self, window):
        window.effects_ui.open_shelf()
        card = window.overlays.shelf.cards["speed"]

        QTest.mouseClick(card, Qt.MouseButton.LeftButton)

        assert window.state.stretches == [Stretch(4.0, 6.0, 2)]

    def test_a_card_dropped_on_the_timeline_adds_there(self, window):
        window.effects_ui.open_shelf()
        at = window.rail.mapToGlobal(
            QPoint(round(window.rail.geo.x_for(8.0)), metrics.EFFECTS[0] + 5)
        )

        window.overlays.shelf.dragged.emit("speed", at)
        assert window.rail.effects.drop[0] == "speed"
        window.overlays.shelf.dropped.emit("speed", at)

        (stretch,) = window.state.stretches
        assert (stretch.start, stretch.end) == pytest.approx((7.0, 9.0), abs=0.05)
        assert window.rail.effects.drop is None

    def test_dropped_anywhere_else_adds_nothing(self, window):
        window.overlays.shelf.dropped.emit("speed", window.mapToGlobal(QPoint(5, 5)))

        assert window.state.stretches == []


class TestTheKeys:
    def test_arrows_move_a_tenth_and_with_shift_a_second(self, window, monkeypatch):
        monkeypatch.setattr(window.playback.player, "setPosition", lambda _ms: None)

        QTest.keyClick(window, Qt.Key.Key_Right)
        assert window.state.position == pytest.approx(4.1)
        QTest.keyClick(window, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
        assert window.state.position == pytest.approx(3.1)

    def test_escape_lets_go_of_what_is_selected(self, window):
        window.effects.add("cut")

        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert window.effects.selected is None and window.state.cuts

    def test_the_speed_chip_goes_round(self, window):
        seen = []
        for _ in range(4):
            window.transport.speed_requested.emit()
            seen.append(window.playback.speed)

        assert seen == ["1.5", "2", "0.5", "1"]


class TestSlowSound:
    def test_without_ffmpeg_each_grain_is_played_twice(self):
        chunk = array("h", [1000] * GRAIN * 2).tobytes()

        slowed = kept_sound(chunk, 0, [(0, GRAIN * 2, SLOW)], 1)

        assert len(slowed) == 2 * len(chunk)

    def test_ffmpeg_keeps_its_pitch(self, tmp_path):
        state = _state(stretches=[Stretch(2.0, 4.0, SLOW)])
        exporter = FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / "out.mp4", state, "mp4",
            muted=False, binary="/usr/bin/ffmpeg", fps=30.0,
        )

        assert "atempo=0.5" in " ".join(exporter.arguments())


class TestTheSoundAlone:
    def test_ffmpeg_is_asked_for_no_picture(self, tmp_path):
        exporter = FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / "out.m4a", _state(cuts=[(2.0, 4.0)]), "m4a",
            muted=False, binary="/usr/bin/ffmpeg", fps=30.0,
        )

        args = exporter.arguments()

        assert "-vn" in args and "aac" in args
        assert "-c:v" not in args

    def test_it_is_offered_where_it_can_be_done(self, window, _a_current_ffmpeg):  # noqa: F811
        window.playback.has_sound = lambda: True

        assert "m4a" not in window.exporting.unavailable()

    def test_and_greyed_without_sound(self, window, _a_current_ffmpeg):  # noqa: F811
        window.playback.has_sound = lambda: False

        assert window.exporting.unavailable()["m4a"] == "This recording has no sound"

    def test_writing_it_does_not_save_the_edit(self, window, _a_current_ffmpeg):  # noqa: F811
        window.playback.has_sound = lambda: True
        window.effects.add("cut")

        window.exporting.export_as("m4a")

        assert _FakeExporter.made[0].destination.suffix == ".m4a"
        assert not window.edit.saved
        assert window.exporting.format == "mp4"


class TestTheFooter:
    def test_the_menu_ends_with_the_folder(self, window, monkeypatch):
        opened = []
        monkeypatch.setattr(window.menus, "_show_in_folder", lambda: opened.append(True))

        window.menus.open_export()
        rows = [row[0] for row in window.menus.menu._rows]
        window.menus.menu.chosen.emit("folder")

        assert rows == ["mp4", "gif", "webm", "m4a", "frame", "quiet", "folder"]
        assert opened
