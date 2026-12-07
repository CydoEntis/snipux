"""Drawing on a recording, and when each mark is there."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from player_support import (
    _a_current_ffmpeg,  # noqa: F401 - a fixture
    _drag_to,
    _FakeExporter,
    _mark,
    _picture,
    _recording,
    _system_ffmpeg_is,
    exporting,  # noqa: F401 - a fixture
    qapp,  # noqa: F401 - a fixture
    rail,  # noqa: F401 - a fixture
    windows,  # noqa: F401 - a fixture
)

from snipux.design import tokens
from snipux.player import TrimState
from snipux.player import exporting as exporting_module
from snipux.player.export import Mp4Exporter
from snipux.player.export.ffmpeg.ink import ink_graph, ink_layers
from snipux.shapes import Blackout, Blur, Rectangle, Spotlight


class TestDrawingOnARecording:
    """The image editor's tools, over a frame (`snipux.annotate`)."""

    @pytest.fixture
    def window(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        # An empty file: what it says of that would put the tools away.
        window.playback.player.errorOccurred.disconnect()
        window.resize(1000, 700)
        window.show()
        window.state.duration = window.state.end = 10.0
        window.canvas.set_frame(_picture())
        QApplication.processEvents()
        return window

    def _drag(self, window, tool, start, end):
        """A drag between two points of the video's own pixels."""
        canvas = window.canvas
        window._bar.select_tool(tool)
        start, end = (canvas.to_widget(QPointF(*p)) for p in (start, end))
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start.toPoint())
        canvas.mouseMoveEvent(_drag_to(end))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end.toPoint())

    def test_a_mark_is_in_the_videos_own_pixels_at_any_zoom(self, window):
        window.canvas.set_zoom(160)

        self._drag(window, "rect", (10, 10), (60, 40))

        (mark,) = window._store.marks
        assert (mark.start - QPointF(10, 10)).manhattanLength() < 2
        assert (mark.end - QPointF(60, 40)).manhattanLength() < 2

    def test_a_press_draws_and_does_not_play(self, window, monkeypatch):
        played = []
        monkeypatch.setattr(window.playback.player, "play", lambda: played.append(True))

        self._drag(window, "rect", (10, 10), (60, 40))
        QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton,
                         pos=window.canvas.picture_rect().center().toPoint())

        assert played == []

    def _click(self, window, at):
        QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton,
                         pos=window.canvas.to_widget(QPointF(*at)).toPoint())

    def test_a_click_on_nothing_with_select_plays(self, window, monkeypatch):
        played = []
        monkeypatch.setattr(window.playback.player, "play", lambda: played.append(True))

        self._click(window, (50, 30))

        assert played == [True]

    def test_a_click_on_a_mark_or_to_let_go_of_one_does_not(self, window, monkeypatch):
        played = []
        monkeypatch.setattr(window.playback.player, "play", lambda: played.append(True))
        window._store.add(_mark(Blackout, (10, 10), (40, 40)))

        self._click(window, (20, 20))
        assert window.canvas.selected is not None
        self._click(window, (80, 50))
        assert window.canvas.selected is None

        assert played == []

    def test_a_click_that_closes_a_menu_does_not(self, window, monkeypatch):
        played = []
        monkeypatch.setattr(window.playback.player, "play", lambda: played.append(True))
        window.bar_menus.toggle_family("shapes")

        self._click(window, (50, 30))

        assert played == [] and window.bar_menus.families["shapes"].isHidden()

    def test_drawing_stops_it_on_the_frame_drawn_on(self, window, monkeypatch):
        paused = []
        monkeypatch.setattr(window.playback.player, "pause", lambda: paused.append(True))

        self._drag(window, "rect", (10, 10), (60, 40))

        assert paused

    def test_the_bars_cover_none_of_the_picture(self, window):
        picture = window.canvas.picture_rect().toAlignedRect()

        assert not picture.isEmpty()
        assert not picture.intersects(window._bar.geometry())
        assert not picture.intersects(window.transport.geometry())
        assert not window._bar.geometry().intersects(window.transport.geometry())

    def test_the_marks_are_painted_on_every_frame(self, window):
        window._store.add(_mark(Blackout))

        for colour in ("#ffffff", "#00ff00"):
            window.canvas.set_frame(_picture(colour))
            shown = window.canvas.ink.composited()
            assert shown.pixelColor(20, 20) == QColor(tokens.BLACKOUT_FILL)
            assert shown.pixelColor(80, 50) == QColor(colour)

    def test_a_mark_is_an_unexported_edit_and_undo_takes_it_back(self, window):
        assert not window.has_unsaved_work

        self._drag(window, "rect", (10, 10), (60, 40))
        assert window.has_unsaved_work
        assert "Unsaved edits" in window.pending_label.text()

        QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert not window._store

    def test_the_export_has_the_marks_and_a_name_of_its_own(self, window):
        mark = _mark(Rectangle)
        window._store.add(mark)

        window.exporting.run()

        (exporter,) = _FakeExporter.made
        assert exporter.marks == [mark] and exporter.size == QSize(100, 60)
        assert exporter.destination.name == "clip (edited).mp4"
        assert not window.has_unsaved_work

    def test_a_label_still_being_typed_is_exported(self, window):
        window._bar.select_tool("text")
        QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton,
                         pos=window.canvas.picture_rect().center().toPoint())
        window.canvas.labels.editor.field.setText("here")

        window.exporting.run()

        assert [mark.text for mark in _FakeExporter.made[0].marks] == ["here"]

    def test_a_mark_made_during_an_export_is_still_unexported(self, window):
        _FakeExporter.slow = True
        window._store.add(_mark(Rectangle))
        window.exporting.run()
        window._store.add(_mark(Rectangle, (50, 10), (90, 40)))

        _FakeExporter.made[0].finish()

        assert window.has_unsaved_work

    @pytest.mark.parametrize("tool_format", ["mp4", "gif"])
    def test_without_ffmpeg_the_marks_go_too(self, window, monkeypatch, tool_format):
        class _Own(_FakeExporter):
            def __init__(
                self, source, destination, state, *, marks, muted=True, crop=None, views=None,
                parent=None,
            ):
                super().__init__(
                    source, destination, state, tool_format, muted=muted,
                    binary="", fps=30, marks=marks, parent=parent,
                )

        _system_ffmpeg_is(monkeypatch, None)
        monkeypatch.setattr(exporting_module, "Mp4Exporter", _Own)
        monkeypatch.setattr(exporting_module, "GifExporter", _Own)
        window.exporting.format = tool_format
        mark = _mark(Rectangle)
        window._store.add(mark)

        window.exporting.run()

        assert _FakeExporter.made[0].marks == [mark]

    def test_a_saved_frame_has_the_marks(self, window, tmp_path):
        window._store.add(_mark(Blackout))
        window.exporting.format = "frame"

        window.exporting.run()

        saved = QImage(str(tmp_path / "clip.png"))
        assert saved.pixelColor(20, 20) == QColor(tokens.BLACKOUT_FILL)
        assert saved.pixelColor(80, 50) == QColor("#202020")

    def test_another_recording_starts_clean(self, window, tmp_path):
        window._store.add(_mark(Rectangle))
        window.opening.confirm_discard = lambda: True

        window.open_path(_recording(tmp_path, "other.mp4"))

        assert not window._store and not window._store.can_undo
        assert not window.has_unsaved_work
        assert window._bar.active_tool == tokens.SELECT_TOOL

    def test_the_letters_are_the_tools_and_shift_makes_them_the_clips(self, window):
        window.state.position = 4.0

        QTest.keyClick(window, Qt.Key.Key_O)
        assert window._bar.active_tool == "ellipse"
        QTest.keyClick(window, Qt.Key.Key_I)
        assert window._bar.active_tool == "eyedropper"
        assert (window.state.start, window.state.end) == (0.0, 10.0)

        QTest.keyClick(window, Qt.Key.Key_I, Qt.KeyboardModifier.ShiftModifier)
        QTest.keyClick(window, Qt.Key.Key_M)
        assert window.state.start == 4.0 and window.edit.muted
        assert window._bar.active_tool == "eyedropper"

    def test_escape_puts_the_tool_down_and_leaves_the_window(self, window):
        window._bar.select_tool("rect")

        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert window._bar.active_tool == tokens.SELECT_TOOL and window.isVisible()

    def test_ctrl_c_and_ctrl_s_are_the_footers(self, window, monkeypatch):
        done = []
        monkeypatch.setattr(window.exporting, "copy_file", lambda: done.append("copy"))
        monkeypatch.setattr(window.exporting, "run", lambda: done.append("export"))

        QTest.keyClick(window, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(window, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)

        assert done == ["copy", "export"]


class TestWhenAMarkIsThere:
    @pytest.fixture
    def window(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        window.playback.player.errorOccurred.disconnect()
        window.resize(1000, 700)
        window.show()
        window.state.duration = window.state.end = 10.0
        window.state.fps = 30.0
        window.canvas.set_frame(_picture(), 4.0)
        QApplication.processEvents()
        return window

    @pytest.fixture
    def mark(self, window):
        mark = _mark(Blackout)
        window._store.add(mark)
        window.canvas.selection.select(mark)
        return mark

    @staticmethod
    def _on(window):
        (mark,) = window._store.marks
        return [
            number for number in range(300) if mark.shows_at(number / 30)
        ]

    def test_a_new_one_is_on_the_whole_clip(self, window, mark):
        assert mark.span is None
        assert "whole clip" in window.panel.readout.text()

    def test_from_here_starts_on_the_frame_on_screen(self, window, mark):
        window.panel.show_from_button.clicked.emit()

        assert self._on(window) == list(range(120, 300))

    def test_to_here_ends_with_it(self, window, mark):
        window.panel.show_to_button.clicked.emit()

        assert self._on(window) == list(range(0, 121))

    def test_both_are_one_frame_at_least(self, window, mark):
        window.mark_times.show_from()
        window.mark_times.show_to()

        assert self._on(window) == [120]

    def test_from_here_past_its_end_is_on_to_the_end(self, window, mark):
        window.mark_times._set(1.0, 2.0)

        window.mark_times.show_from()

        assert self._on(window) == list(range(120, 300))

    def test_to_here_before_its_start_is_on_from_the_start(self, window, mark):
        window.mark_times._set(6.0, 8.0)

        window.mark_times.show_to()

        assert self._on(window) == list(range(0, 121))

    def test_whole_clip_takes_it_off_again_and_undo_puts_it_back(self, window, mark):
        window.mark_times.show_from()
        window.panel.show_always_button.clicked.emit()
        assert window._store.marks[0].span is None

        window._store.undo()

        assert window._store.marks[0].span is not None
        assert "on from" in window.panel.readout.text()

    def test_it_is_on_screen_then_and_only_then(self, window, mark):
        window.mark_times._set(3.0, 5.0)
        window.canvas.selection.select(None)

        for at, shown in ((2.0, False), (4.0, True), (6.0, False)):
            window.canvas.set_frame(_picture("#ffffff"), at)
            picture = window.canvas.marked_frame()
            assert (picture.pixelColor(20, 20) != QColor("#ffffff")) is shown
            assert window.canvas.ink.composited().pixelColor(20, 20) == picture.pixelColor(20, 20)

    def test_what_is_not_there_is_not_clicked_or_erased(self, window, mark):
        window.mark_times._set(3.0, 5.0)
        window.canvas.selection.select(None)
        window.canvas.set_frame(_picture(), 6.0)
        middle = window.canvas.to_widget(QPointF(25, 20)).toPoint()

        QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton, pos=middle)
        assert window.canvas.selected is None

        window._bar.select_tool("eraser")
        QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton, pos=middle)
        assert len(window._store) == 1

    def test_the_selected_one_stays_so_while_another_frame_is_found(self, window, mark):
        window.mark_times._set(3.0, 5.0)
        window.canvas.set_frame(_picture(), 6.0)
        window.canvas.grab()

        assert window.canvas.selected is not None
        window.mark_times.show_to()
        assert self._on(window)[-1] == 180

    def test_the_row_is_the_marks_only_while_one_is_selected(self, window, mark):
        assert not window.panel.show_from_button.isHidden() and window.panel.mark_in_button.isHidden()

        window.canvas.selection.select(None)

        assert window.panel.show_from_button.isHidden() and not window.panel.mark_in_button.isHidden()

    def test_the_arrows_move_the_mark_and_the_comma_steps(self, window, mark):
        stepped = []
        window.playback.step = stepped.append

        QTest.keyClick(window, Qt.Key.Key_Right)
        QTest.keyClick(window, Qt.Key.Key_Comma)
        QTest.keyClick(window, Qt.Key.Key_Period)

        assert stepped == [-1, 1]
        assert window._store.marks[0].start == mark.start + QPointF(1, 0)

    def test_the_lane_is_there_for_as_long_as_there_is_a_recording(self, window):
        assert window.rail.height() == tokens.PlayerMetric.RAIL_H + tokens.PlayerMetric.LANE_H

        window._show_video_page(False)

        assert window.rail.height() == tokens.PlayerMetric.RAIL_H

    def test_an_edge_dragged_in_the_lane_is_one_step(self, window, mark):
        window.mark_times._set(2.0, 8.0)
        rail = window.rail
        y = rail.height() - 5
        start = QPoint(round(rail.geo.x_for(2.0)), y)

        QTest.mousePress(rail, Qt.MouseButton.LeftButton, pos=start)
        for seconds in (3.0, 4.0):
            rail.drag_to(QPointF(rail.mapToGlobal(QPoint(round(rail.geo.x_for(seconds)), y))))
        QTest.mouseRelease(rail, Qt.MouseButton.LeftButton, pos=start)

        start, end = window._store.marks[0].span
        assert start == pytest.approx(4.0, abs=0.05) and end == 8.0
        window._store.undo()
        assert window._store.marks[0].span == (2.0, 8.0)

    def test_the_bar_itself_is_moved_and_a_click_on_it_is_not_a_move(self, window, mark):
        window.mark_times._set(2.0, 4.0)
        rail = window.rail
        y = rail.height() - 5
        at = QPoint(round(rail.geo.x_for(3.0)), y)

        QTest.mouseClick(rail, Qt.MouseButton.LeftButton, pos=at)
        assert window._store.marks[0].span == (2.0, 4.0)

        QTest.mousePress(rail, Qt.MouseButton.LeftButton, pos=at)
        rail.drag_to(QPointF(rail.mapToGlobal(QPoint(round(rail.geo.x_for(6.0)), y))))
        QTest.mouseRelease(rail, Qt.MouseButton.LeftButton, pos=at)
        start, end = window._store.marks[0].span
        assert start == pytest.approx(5.0, abs=0.05) and end == pytest.approx(7.0, abs=0.05)

    def test_the_lane_paints(self, window, mark):
        window.mark_times._set(2.0, 4.0)
        rail = window.rail
        shot = rail.grab().toImage()
        ratio = shot.devicePixelRatio()
        y = rail.height() - tokens.PlayerMetric.LANE_H // 2

        def at(seconds):
            return shot.pixelColor(round(rail.geo.x_for(seconds) * ratio), round(y * ratio))

        assert at(3.0) == QColor(tokens.PlayerColor.LANE_BAR_ON)
        assert at(6.0) != at(3.0)

    def test_ffmpeg_is_told_when_each_layer_is_there(self):
        layers = ink_layers(
            [replace(_mark(Blackout), span=(2.0, 4.0)),
             replace(_mark(Blackout), span=(2.0, 4.0)),
             _mark(Rectangle),
             replace(_mark(Blur), span=(1.0, 3.0))],
            QSize(100, 60),
        )

        graph, _out = ink_graph(layers, seek=1.0)

        # The two that are on together are one picture.
        assert [layer.span for layer in layers] == [(2.0, 4.0), None, (1.0, 3.0)]
        assert graph.count("enable=") == 2
        assert "enable='gte(t,1.0000)*lt(t,3.0000)'" in graph
        assert "enable='gte(t,0.0000)*lt(t,2.0000)'" in graph

    def test_spotlights_on_at_once_are_one_dim_at_every_moment(self):
        early = replace(_mark(Spotlight, (0, 0), (20, 20)), span=(0.0, 4.0))
        late = replace(_mark(Spotlight, (60, 0), (80, 20)), span=(2.0, 6.0))

        layers = ink_layers([early, late], QSize(100, 60))

        holes = {
            layer.span: tuple(
                layer.picture.pixelColor(x, 5).alpha() == 0 for x in (5, 70)
            )
            for layer in layers
        }
        assert holes == {
            (0.0, 2.0): (True, False), (2.0, 4.0): (True, True), (4.0, 6.0): (False, True),
        }

    def test_without_ffmpeg_only_the_marks_on_then_are_drawn(self, tmp_path):
        exporter = Mp4Exporter(
            tmp_path / "in.webm", tmp_path / "out.mp4",
            TrimState(duration=10.0, start=0.0, end=10.0), muted=True,
            marks=[replace(_mark(Blackout), span=(2.0, 4.0))],
        )

        colours = [
            exporter._inked(_picture("#ffffff"), at).pixelColor(20, 20)
            for at in (1.9, 2.0, 4.0)
        ]

        assert colours == [
            QColor("#ffffff"), QColor(tokens.BLACKOUT_FILL), QColor("#ffffff")
        ]
