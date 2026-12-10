"""A callout on the overlay: point, then place its words (#105)."""

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux.design import tokens
from snipux.marks import ToolStyles
from snipux.overlay import OverlayWindow
from snipux.popovers import StylePopover
from snipux.shapes import Callout

from overlay_support import make_frame, qapp  # noqa: F401 - a fixture

TIP = QPoint(100, 100)


@pytest.fixture
def overlay():
    frame = make_frame(image_size=(300, 300), logical_size=(300, 300))
    window = OverlayWindow(frame)
    window.set_selection(QRect(0, 0, 300, 300))
    window.show()
    QTest.qWaitForWindowExposed(window)
    window.bar.select_tool("callout")
    yield window
    window.ink.text_editor.abandon()
    window.close()


def drag(overlay, start: QPoint, end: QPoint) -> None:
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(overlay, end)
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)
    QApplication.processEvents()


def type_words(overlay, words: str) -> None:
    field = overlay.ink.text_editor.field
    QTest.keyClicks(field, words)
    QTest.keyClick(field, Qt.Key.Key_Return)


class TestPointThenPlace:
    @pytest.mark.parametrize(
        "end,facing",
        [
            (QPoint(170, 110), "left"),
            (QPoint(30, 90), "right"),
            (QPoint(110, 170), "top"),
            (QPoint(90, 30), "bottom"),
        ],
    )
    def test_the_press_is_the_tip_whichever_way_it_is_dragged(self, overlay, end, facing):
        drag(overlay, TIP, end)
        type_words(overlay, "Look")

        [mark] = overlay.ink.marks
        assert mark.tail()[0] == QPointF(TIP)
        assert mark.end == QPointF(end)
        assert mark.facing() == facing

    def test_the_body_opens_at_the_release_point(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))
        type_words(overlay, "Look")

        body = overlay.ink.marks[0].body_rect()
        assert body.left() == pytest.approx(170)
        assert body.center().y() == pytest.approx(110)

    def test_nothing_is_a_mark_until_words_are_committed(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))

        assert overlay.ink.marks == ()
        assert overlay.ink.text_editor.is_active()

    def test_a_click_places_a_body_with_no_tail_there(self, overlay):
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=TIP)
        QApplication.processEvents()
        type_words(overlay, "Here")

        [mark] = overlay.ink.marks
        assert mark.tail() is None
        assert mark.body_rect().topLeft() == QPointF(TIP)

    def test_a_drag_under_eight_pixels_is_a_click(self, overlay):
        drag(overlay, TIP, TIP + QPoint(5, 4))
        type_words(overlay, "Here")

        assert overlay.ink.marks[0].tail() is None


class TestVisibleTheWholeTime:
    def test_it_is_drawn_while_dragging(self, overlay):
        before = overlay.grab(QRect(160, 90, 60, 40)).toImage()
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=TIP)
        QTest.mouseMove(overlay, QPoint(170, 110))

        during = overlay.grab(QRect(160, 90, 60, 40)).toImage()

        assert isinstance(overlay.ink.in_progress, Callout)
        assert during != before
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(170, 110))

    def test_it_stays_drawn_while_the_field_is_open(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))
        pending = overlay.ink.pending_callout
        area = pending.body_rect().toAlignedRect()
        shown = overlay.grab(area).toImage()

        overlay.ink.pending_callout = None
        hidden = overlay.grab(area).toImage()
        overlay.ink.pending_callout = pending

        assert shown != hidden

    def test_the_words_are_painted_as_they_are_typed(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))
        area = QRect(160, 80, 140, 60)
        empty = overlay.grab(area).toImage()

        QTest.keyClicks(overlay.ink.text_editor.field, "Look")

        assert overlay.grab(area).toImage() != empty
        assert overlay.ink.marks == ()

    def test_the_field_itself_shows_nothing_and_takes_no_clicks(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))
        field = overlay.ink.text_editor.field

        assert "transparent" in field.styleSheet()
        assert field.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def test_a_text_label_after_it_gets_its_own_visible_field(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))
        type_words(overlay, "Look")
        overlay.bar.select_tool("text")

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(40, 250))

        field = overlay.ink.text_editor.field
        assert "rgba(" in field.styleSheet()
        assert not field.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        assert field.width() > 1


class TestNothingTypedNothingAdded:
    def test_committing_an_empty_field_adds_no_mark(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))

        QTest.keyClick(overlay.ink.text_editor.field, Qt.Key.Key_Return)

        assert overlay.ink.marks == ()
        assert overlay.ink.pending_callout is None

    def test_escape_adds_no_mark_even_with_words_typed(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))
        QTest.keyClicks(overlay.ink.text_editor.field, "a draft")

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.ink.marks == ()
        assert not overlay.ink.text_editor.is_active()

    def test_a_second_callout_commits_the_first(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))
        QTest.keyClicks(overlay.ink.text_editor.field, "first")

        drag(overlay, QPoint(40, 200), QPoint(100, 210))

        [mark] = overlay.ink.marks
        assert mark.text == "first"
        assert overlay.ink.pending_callout is not None


class TestStillOneMark:
    def test_one_undo_removes_body_tail_and_words(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))
        type_words(overlay, "hello")
        assert len(overlay.ink.marks) == 1

        overlay.ink.undo()

        assert overlay.ink.marks == ()

    def test_the_eraser_takes_all_of_it_from_a_click_on_the_body(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))
        type_words(overlay, "hello")
        body = overlay.ink.marks[0].body_rect()
        overlay.tools.set_eraser_active(True)

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=body.center().toPoint())

        assert overlay.ink.marks == ()

    def test_the_eraser_takes_all_of_it_from_a_click_on_the_tail(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))
        type_words(overlay, "hello")
        overlay.tools.set_eraser_active(True)

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(130, 104))

        assert overlay.ink.marks == ()

    def test_words_still_being_typed_go_into_the_picture(self, overlay):
        drag(overlay, TIP, QPoint(170, 110))
        QTest.keyClicks(overlay.ink.text_editor.field, "hello")

        overlay.delivery.rendered_image()

        [mark] = overlay.ink.marks
        assert mark.text == "hello"


class TestStyle:
    def test_the_popover_shows_texts_sections(self):
        popover = StylePopover(ToolStyles())

        popover.set_tool("callout")

        assert popover.sections() == tokens.STYLE_SECTIONS["text"] == ["color", "size"]
        assert popover._fill_button.isHidden() and popover._dash_button.isHidden()

    def test_the_hint_still_says_drag_from_the_thing_then_type(self):
        hint = tokens.TOOL_HINTS["callout"].lower()

        assert "drag from the thing" in hint and "then type" in hint
