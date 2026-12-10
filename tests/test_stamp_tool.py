"""The stamp tool on the overlay, in the image editor and in the recording
editor, and the menu it is picked from."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from overlay_support import make_frame, qapp  # noqa: F401 - a fixture
from player_support import (
    _a_current_ffmpeg,  # noqa: F401 - a fixture
    _drag_to,
    _picture,
    _recording,
    exporting,  # noqa: F401 - a fixture
    windows,  # noqa: F401 - a fixture
)
from review_support import _move, _press, _release, make_image

from snipux import markedit, setup_desktop
from snipux.design import tokens
from snipux.overlay import OverlayWindow
from snipux.player import TrimState
from snipux.player.export import GifExporter, Mp4Exporter
from snipux.player.export.ffmpeg.ink import ink_layers
from snipux.popovers import StampMenu
from snipux.review import ReviewWindow
from snipux.shapes import Stamp

GREEN = QColor(tokens.DEFAULT_STYLE["stamp"]["color"])


def _near(colour: QColor, wanted: QColor, slack: int = 40) -> bool:
    return all(abs(a - b) <= slack for a, b in zip(colour.getRgb()[:3], wanted.getRgb()[:3]))


def _stamp(kind="check", start=(10, 10), end=(50, 50), colour="#ff0000") -> Stamp:
    return Stamp(
        colour=QColor(colour), stroke_width=5, start=QPointF(*start), end=QPointF(*end),
        kind=kind,
    )


class TestOnTheOverlay:
    @pytest.fixture
    def overlay(self):
        overlay = OverlayWindow(make_frame(image_size=(300, 300), logical_size=(300, 300)))
        overlay.set_selection(QRect(0, 0, 300, 300))
        return overlay

    @staticmethod
    def _drag(overlay, start, end):
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(*start))
        QTest.mouseMove(overlay, QPoint(*end))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(*end))

    def test_k_arms_it(self, overlay):
        QTest.keyClick(overlay, Qt.Key.Key_K)

        assert overlay.bar.active_tool == "stamp"

    def test_a_click_places_the_picked_stamp_at_its_default_size(self, overlay):
        overlay.bar.select_tool("stamp")

        self._drag(overlay, (100, 100), (100, 100))

        (mark,) = overlay.ink.marks
        box = markedit.bounds(mark)
        assert isinstance(mark, Stamp) and mark.kind == tokens.STAMP_DEFAULT
        assert box.size().toSize() == QSize(tokens.Metric.STAMP_SIDE, tokens.Metric.STAMP_SIDE)
        assert box.center() == QPointF(100, 100)
        assert mark.colour == GREEN

    def test_a_drag_places_it_at_the_dragged_size(self, overlay):
        overlay.bar.select_tool("stamp")

        self._drag(overlay, (50, 50), (170, 170))

        assert markedit.bounds(overlay.ink.marks[0]) == QRectF(50, 50, 120, 120)

    def test_undo_takes_it_back(self, overlay):
        overlay.bar.select_tool("stamp")
        self._drag(overlay, (100, 100), (100, 100))

        QTest.keyClick(overlay, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)

        assert overlay.ink.marks == ()

    def test_the_eraser_takes_it_off(self, overlay):
        overlay.bar.select_tool("stamp")
        self._drag(overlay, (100, 100), (100, 100))
        overlay.bar.select_tool("eraser")

        self._drag(overlay, (105, 100), (105, 100))

        assert overlay.ink.marks == ()

    def test_the_markers_flyout_leads_to_every_stamp(self, overlay):
        overlay.bar.button("markers").click()

        overlay.popups.current.buttons["stamp"].click()

        assert overlay.bar.active_tool == "stamp"
        assert overlay.popups.current is overlay.menus.stamps

    @pytest.mark.parametrize("kind", ["check", "cross", "warning"])
    def test_the_markers_flyout_picks_a_stamp_in_one_press(self, overlay, kind):
        overlay.bar.button("markers").click()

        overlay.popups.current.buttons[kind].click()

        assert overlay.bar.active_tool == "stamp"
        assert overlay.tools.styles.of("stamp").stamp == kind
        assert not overlay.menus.is_open()

    def test_a_pick_is_put_down_from_then_on_and_remembered(self, overlay):
        overlay.menus.toggle_family("stamp")

        overlay.menus.stamps.cells["heart"].click()
        self._drag(overlay, (100, 100), (100, 100))

        assert overlay.menus.stamps.isHidden()
        assert overlay.bar.active_tool == "stamp"
        assert overlay.ink.marks[0].kind == "heart"
        assert setup_desktop.load_last_stamp() == "heart"

    def test_the_next_snip_starts_with_the_one_picked_last(self):
        setup_desktop.save_last_stamp("bug")

        overlay = OverlayWindow(make_frame(image_size=(100, 100), logical_size=(100, 100)))

        assert overlay.tools.styles.of("stamp").stamp == "bug"

    def test_the_menu_opens_ticked_at_the_current_stamp_in_its_colour(self, overlay):
        overlay.tools.styles.update("stamp", stamp="todo", colour="#0000ff")

        overlay.menus.toggle_family("stamp")

        menu = overlay.menus.stamps
        assert menu.current == "todo" and menu.cells["todo"].is_selected
        assert menu.cells["star"].colour == QColor("#0000ff")


class TestInTheImageEditor:
    @pytest.fixture
    def window(self):
        window = ReviewWindow(make_image())
        window.show()
        QTest.qWaitForWindowExposed(window)
        yield window
        window.hide()
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    @staticmethod
    def _drag(window, start, end):
        canvas = window._canvas
        start, end = (canvas.to_widget(QPointF(*point)) for point in (start, end))
        canvas.mousePressEvent(_press(canvas, start.x(), start.y()))
        canvas.mouseMoveEvent(_move(canvas, end.x(), end.y()))
        canvas.mouseReleaseEvent(_release(canvas, end.x(), end.y()))

    def _placed(self, window, at=(200, 200)):
        window._bar.select_tool("stamp")
        self._drag(window, at, at)
        window._bar.select_tool(tokens.SELECT_TOOL)
        (mark,) = window._store.marks
        return mark

    def test_a_click_places_it_in_the_pictures_pixels(self, window):
        mark = self._placed(window)

        assert markedit.bounds(mark).center() == QPointF(200, 200)

    def test_it_is_moved_as_one_step(self, window):
        mark = self._placed(window)

        self._drag(window, (200, 200), (260, 230))

        (moved,) = window._store.marks
        assert (markedit.bounds(moved).center() - QPointF(260, 230)).manhattanLength() < 2
        window._store.undo()
        assert window._store.marks[0] is mark

    def test_a_corner_handle_resizes_it(self, window):
        mark = self._placed(window)
        self._drag(window, (200, 200), (200, 200))
        corner = markedit.bounds(mark).bottomRight()

        self._drag(window, (corner.x(), corner.y()), (corner.x() + 40, corner.y() + 40))

        (resized,) = window._store.marks
        assert resized.painted_rect().width() == pytest.approx(tokens.Metric.STAMP_SIDE + 40, abs=2)

    def test_it_is_recoloured_and_stays_the_same_stamp(self, window):
        self._placed(window)
        self._drag(window, (200, 200), (200, 200))

        window.styling.mark_styles.update("stamp", colour="#0000ff")
        window.styling.on_changed("stamp")

        (mark,) = window._store.marks
        assert mark.colour == QColor("#0000ff") and mark.kind == tokens.STAMP_DEFAULT

    def test_delete_takes_it_off_and_undo_puts_it_back(self, window):
        mark = self._placed(window)
        self._drag(window, (200, 200), (200, 200))

        QTest.keyClick(window, Qt.Key.Key_Delete)
        assert not window._store
        window._store.undo()

        assert window._store.marks[0] is mark

    def test_a_pick_from_its_menu_is_remembered(self, window):
        window.bar_menus.toggle_family("stamp")

        window.bar_menus.stamps.cells["fixed"].click()

        assert window._bar.active_tool == "stamp"
        assert setup_desktop.load_last_stamp() == "fixed"


class TestInTheRecordingEditor:
    @pytest.fixture
    def window(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        window.playback.player.errorOccurred.disconnect()
        window.resize(1000, 700)
        window.show()
        window.state.duration = window.state.end = 10.0
        window.canvas.set_frame(_picture())
        QApplication.processEvents()
        return window

    def test_a_click_places_one_on_the_whole_clip(self, window):
        canvas = window.canvas
        window._bar.select_tool("stamp")
        at = canvas.to_widget(QPointF(50, 30))
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=at.toPoint())
        canvas.mouseMoveEvent(_drag_to(at))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=at.toPoint())

        (mark,) = window._store.marks
        assert isinstance(mark, Stamp) and mark.span is None

    def test_ffmpeg_is_told_when_it_is_there(self):
        layers = ink_layers([replace(_stamp(), span=(2.0, 4.0))], QSize(100, 60))

        (layer,) = layers
        assert layer.span == (2.0, 4.0)
        found = [
            (x, y) for x in range(layer.picture.width()) for y in range(layer.picture.height())
            if _near(layer.picture.pixelColor(x, y), QColor("#ff0000"))
        ]
        assert found

    @pytest.mark.parametrize(
        "exporter_class,more", [(Mp4Exporter, {"muted": True}), (GifExporter, {})]
    )
    def test_without_ffmpeg_it_is_drawn_only_while_it_is_there(
        self, tmp_path, exporter_class, more
    ):
        exporter = exporter_class(
            tmp_path / "in.webm", tmp_path / f"out.{exporter_class.__name__}",
            TrimState(duration=10.0, start=0.0, end=10.0),
            marks=[replace(_stamp("cross"), span=(2.0, 4.0))], **more,
        )

        # The middle of the cross, where its two bars meet.
        colours = [
            exporter._inked(_picture("#ffffff"), at).pixelColor(30, 30) for at in (1.9, 3.0, 4.0)
        ]

        assert colours[0] == QColor("#ffffff") and colours[2] == QColor("#ffffff")
        assert _near(colours[1], QColor("#ff0000"))


class TestTheMenu:
    def test_it_offers_every_stamp(self):
        assert list(StampMenu().cells) == tokens.STAMP_KINDS

    @pytest.mark.parametrize("kind", tokens.STAMP_KINDS)
    def test_each_cell_paints_its_stamp_inside_its_box(self, kind):
        menu = StampMenu()
        menu.set_colour("#ff0000")
        cell = menu.cells[kind]

        shot = cell.grab().toImage()

        scale = shot.devicePixelRatio()
        box = cell.stamp().painted_rect()
        inside = QRect(
            int(box.left() * scale) - 1, int(box.top() * scale) - 1,
            int(box.width() * scale) + 3, int(box.height() * scale) + 3,
        )
        red = [
            (x, y) for x in range(shot.width()) for y in range(shot.height())
            if _near(shot.pixelColor(x, y), QColor("#ff0000"))
        ]
        assert len(red) > 20
        assert all(inside.contains(x, y) for x, y in red)

    def test_a_pick_is_ticked_reported_and_closes_it(self):
        menu = StampMenu()
        picked = []
        menu.stampPicked.connect(picked.append)
        menu.show()

        menu.cells["warning"].click()

        assert picked == ["warning"] and menu.current == "warning"
        assert menu.cells["warning"].is_selected and not menu.cells["check"].is_selected
        assert menu.isHidden()
