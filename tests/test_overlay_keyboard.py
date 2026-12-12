"""The overlay's keys."""

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QLineEdit, QSlider, QWidget

import snipux.output as output_module
from snipux.design import tokens
from snipux.shapes import Rectangle, Text
from snipux.overlay import OverlayWindow

from overlay_support import _styled_overlay, make_frame, qapp


class TestKeyboardToolShortcuts:
    """Each letter arms its tool: `tokens.SHORTCUTS`, but for E and C, which
    here open Edit and the colour."""

    RED = QColor(255, 0, 0)

    def _overlay(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        return overlay

    @pytest.mark.parametrize(
        "letter,tool",
        [
            item for item in tokens.SHORTCUTS.items()
            if item[0] not in "ECI"
        ]
        + [("N", "step"), ("X", "eraser"), ("V", "select")],
    )
    def test_letter_selects_its_tool(self, letter, tool):
        overlay = self._overlay()
        key = getattr(Qt.Key, f"Key_{letter}")

        QTest.keyClick(overlay, key)

        assert overlay.bar.active_tool == tool

    def test_i_borrows_one_click_and_leaves_the_tool_in_hand(self):
        overlay = self._overlay()
        overlay.bar.select_tool("pen")

        QTest.keyClick(overlay, Qt.Key.Key_I)

        assert overlay.eyedropper.active
        assert overlay.bar.active_tool == "pen"
        QTest.keyClick(overlay, Qt.Key.Key_I)
        assert not overlay.eyedropper.active

    def test_selecting_eraser_by_key_arms_it_same_as_a_click(self):
        # Mirrors test_clicking_the_eraser_tool_button_arms_the_eraser --
        # a shortcut has to produce the same _on_tool_selected side effect
        # a button click does, not just move the active-tool highlight.
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_X)

        assert overlay.tools.eraser_active

    def test_shift_c_arms_the_callout(self):
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_C, Qt.KeyboardModifier.ShiftModifier)

        assert overlay.bar.active_tool == "callout"

    def test_c_puts_the_tools_options_away_and_brings_them_back(self):
        overlay = self._overlay()
        overlay.show()
        overlay.bar.select_tool("pen")
        assert overlay.tool_options.is_open

        QTest.keyClick(overlay, Qt.Key.Key_C)
        assert not overlay.tool_options.is_open

        QTest.keyClick(overlay, Qt.Key.Key_C)
        assert overlay.tool_options.is_open
        assert not overlay.popups.is_open

    def test_e_finishes_in_edit(self, monkeypatch):
        overlay = self._overlay()
        asked = []
        monkeypatch.setattr(overlay.delivery, "finish_as", asked.append)

        QTest.keyClick(overlay, Qt.Key.Key_E)

        assert asked == ["Open"]

    def test_switching_tool_by_key_disarms_the_eraser(self):
        overlay = self._overlay()
        QTest.keyClick(overlay, Qt.Key.Key_X)
        assert overlay.tools.eraser_active

        QTest.keyClick(overlay, Qt.Key.Key_P)

        assert not overlay.tools.eraser_active
        assert overlay.bar.active_tool == "pen"


    @pytest.mark.parametrize(
        "letter,tool", [("R", "rect"), ("O", "ellipse"), ("L", "line"), ("A", "arrow")]
    )
    def test_a_shape_key_reaches_its_sibling_and_the_slot_follows(self, letter, tool):
        overlay = self._overlay()

        QTest.keyClick(overlay, getattr(Qt.Key, f"Key_{letter}"))

        assert overlay.bar.active_tool == tool
        assert overlay.bar._tool_buttons["shapes"].icon_name == tool

    def test_b_cycles_the_redaction_family(self):
        overlay = self._overlay()

        seen = []
        for _ in range(5):
            QTest.keyClick(overlay, Qt.Key.Key_B)
            seen.append(
                (overlay.bar.active_tool, overlay.bar._tool_buttons["redact"].icon_name)
            )

        assert seen == [
            ("blur", "blur"),
            ("pixelate", "pixelate"),
            ("blackout", "blackout"),
            ("spotlight", "eye"),
            ("blur", "blur"),
        ]

    def test_b_from_another_tool_arms_the_sibling_the_slot_shows(self):
        overlay = self._overlay()
        overlay.bar.select_tool("blackout")
        overlay.bar.select_tool("pen")

        QTest.keyClick(overlay, Qt.Key.Key_B)

        assert overlay.bar.active_tool == "blackout"


class TestKeyboardUndoRedo:
    """SNX-47 AC: 'Ctrl+Z undoes and Ctrl+Shift+Z redoes.'"""

    RED = QColor(255, 0, 0)

    def _overlay(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(10, 10))
        )
        return overlay

    def test_ctrl_z_undoes_the_newest_mark(self):
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)

        assert overlay.ink.marks == ()
        assert overlay.ink.can_redo

    def test_ctrl_shift_z_redoes_the_undone_mark(self):
        overlay = self._overlay()
        mark = overlay.ink.marks[0]
        QTest.keyClick(overlay, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert overlay.ink.marks == ()

        QTest.keyClick(
            overlay,
            Qt.Key.Key_Z,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        )

        assert overlay.ink.marks == (mark,)


class TestKeyboardEnter:
    """SNX-47 AC: 'Enter copies to the clipboard and dismisses the
    overlay.'
    """

    RED = QColor(255, 0, 0)

    def _overlay(self, with_selection=True):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        if with_selection:
            overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_enter_copies_the_flattened_selection_and_closes(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            output_module, "copy_image_to_clipboard", lambda image: calls.append(image)
        )
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=6, start=QPointF(20, 20), end=QPointF(80, 80))
        )

        QTest.keyClick(overlay, Qt.Key.Key_Return)

        assert len(calls) == 1
        assert calls[0].pixelColor(20, 50) == self.RED
        assert not overlay.isVisible()

    def test_enter_key_variant_also_dismisses(self, monkeypatch):
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", lambda image: None)
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_Enter)

        assert not overlay.isVisible()

    def test_enter_without_a_selection_does_nothing(self, monkeypatch):
        # Nothing to flatten or copy without a selection yet.
        calls = []
        monkeypatch.setattr(
            output_module, "copy_image_to_clipboard", lambda image: calls.append(image)
        )
        overlay = self._overlay(with_selection=False)

        QTest.keyClick(overlay, Qt.Key.Key_Return)

        assert calls == []
        assert overlay.isVisible()


class TestLabelEnterDoesNotDismissOverlay:
    """SNX-76: Return committed a focused label as a Text mark *and* went on
    to fire OverlayWindow.keyPressEvent's own Enter shortcut in the same
    keystroke, copying and closing the overlay the user only meant to add
    one label to. Stock QLineEdit deliberately leaves Return unaccepted
    after emitting editingFinished (so a dialog's default button can still
    fire from inside a focused field), and Qt walks an unaccepted key event
    up the parent-widget chain -- `_commit_text` had already hidden the
    label and dropped its focus by the time that second delivery reached
    `keyboard.suppressed`, so the guard no longer saw an editor there to
    suppress for.

    Every test below delivers the key to `overlay.ink.text_editor.field` itself (or,
    for Escape, to `overlay` -- QLineEdit never claims Escape, so it always
    reached OverlayWindow.keyPressEvent the ordinary way) the way a real
    keystroke would, rather than calling `overlay.keyboard.press` directly --
    that would skip the very propagation this bug depended on and pass
    either way.
    """

    RED = QColor(255, 0, 0)

    def _overlay(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_enter_commits_the_label_and_leaves_the_overlay_open(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            output_module, "copy_image_to_clipboard", lambda image: calls.append(image)
        )
        overlay = self._overlay()
        overlay.bar.select_tool("text")
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QApplication.processEvents()

        QTest.keyClicks(overlay.ink.text_editor.field, "hello")
        QTest.keyClick(overlay.ink.text_editor.field, Qt.Key.Key_Return)

        assert len(overlay.ink.marks) == 1
        assert isinstance(overlay.ink.marks[0], Text)
        assert overlay.ink.marks[0].text == "hello"
        assert overlay.ink.text_editor.field.isHidden()
        assert overlay.isVisible()  # never copied-and-dismissed
        assert calls == []

    def test_a_second_label_does_not_repeat_the_first(self):
        # Enter left the words in the hidden field, and opening the next
        # label committed them again, with no position: a mark that raised
        # on every repaint and every copy from then on.
        overlay = self._overlay()
        overlay.bar.select_tool("text")
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QApplication.processEvents()
        QTest.keyClicks(overlay.ink.text_editor.field, "hello")
        QTest.keyClick(overlay.ink.text_editor.field, Qt.Key.Key_Return)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(120, 120))
        QApplication.processEvents()

        assert [mark.text for mark in overlay.ink.marks] == ["hello"]
        assert overlay.ink.text_editor.field.text() == ""
        QTest.keyClicks(overlay.ink.text_editor.field, "again")
        QTest.keyClick(overlay.ink.text_editor.field, Qt.Key.Key_Return)
        assert [mark.text for mark in overlay.ink.marks] == ["hello", "again"]
        assert all(mark.point is not None for mark in overlay.ink.marks)
        overlay.delivery.rendered_image()  # raised while the stray mark was there

    def test_a_label_still_being_typed_is_in_the_picture(self):
        # The bar's buttons take no focus, so Copy never ended the edit and
        # the snip left without the words on screen.
        overlay = self._overlay()
        bare = overlay.delivery.rendered_image()
        overlay.bar.select_tool("text")
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QApplication.processEvents()
        QTest.keyClicks(overlay.ink.text_editor.field, "hello")

        image = overlay.delivery.rendered_image()

        assert [mark.text for mark in overlay.ink.marks] == ["hello"]
        assert image != bare

    def test_choosing_another_tool_keeps_the_label(self):
        overlay = self._overlay()
        overlay.bar.select_tool("text")
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QApplication.processEvents()
        QTest.keyClicks(overlay.ink.text_editor.field, "hello")

        overlay.bar.select_tool("pen")

        assert [mark.text for mark in overlay.ink.marks] == ["hello"]
        assert overlay.ink.text_editor.field.isHidden()

    def test_escape_abandons_the_label_without_touching_other_marks(self):
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(10, 10))
        )
        overlay.bar.select_tool("text")
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QApplication.processEvents()
        QTest.keyClicks(overlay.ink.text_editor.field, "hello")

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.ink.text_editor.field.isHidden()
        assert len(overlay.ink.marks) == 1
        assert isinstance(overlay.ink.marks[0], Rectangle)  # the earlier mark survives
        assert overlay.isVisible()

    def test_enter_with_no_label_being_edited_still_copies_and_closes(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            output_module, "copy_image_to_clipboard", lambda image: calls.append(image)
        )
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_Return)

        assert len(calls) == 1
        assert not overlay.isVisible()


class TestKeyboardEscapeTwoStage:
    """SNX-47 AC: 'Esc with marks present discards them and toasts, and Esc
    with no marks present closes the overlay without capturing.' The
    two-stage split itself is the decision docs/design/overlay-redesign.md's
    keyboard table leaves to this ticket.
    """

    RED = QColor(255, 0, 0)

    def _overlay(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_escape_with_ink_closes_without_capturing(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            output_module, "copy_image_to_clipboard", lambda image: calls.append(image)
        )
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(10, 10))
        )

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert not overlay.isVisible()
        assert overlay.ink.marks == ()
        assert calls == []

    def test_escape_closes_a_menu_before_anything_else(self):
        overlay = self._overlay()
        overlay.menus.toggle("shapes")

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.isVisible()
        assert not overlay.menus.is_open()

    def test_escape_lets_the_eyedropper_go_before_it_closes(self):
        overlay = self._overlay()
        overlay.eyedropper.start()

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.isVisible()
        assert not overlay.eyedropper.active

    def test_escape_deselects_a_mark_before_it_closes(self):
        overlay = self._overlay()
        mark = Rectangle(
            colour=self.RED, stroke_width=4, start=QPointF(20, 20), end=QPointF(60, 60)
        )
        overlay.ink.add(mark)
        overlay.markpick.select(mark)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.isVisible()
        assert overlay.markpick.selected is None
        QTest.keyClick(overlay, Qt.Key.Key_Escape)
        assert not overlay.isVisible()


def _focused_slider(parent: QWidget) -> QSlider:
    """A slider holding the keyboard focus, standing in for any slider.

    Shown first: a child that was never shown cannot take the focus from a
    window that is on screen.
    """
    slider = QSlider(parent)
    slider.show()
    slider.setFocus()
    return slider


class TestKeyboardShortcutSuppression:
    """SNX-47 AC: 'none of these keys fire while a text label is being
    edited or a slider has focus, and the key reaches the focused widget
    instead.' SNX-79 carves Escape and undo/redo out of that suppression --
    see TestEscapeAndUndoRedoBypassSuppression below for those; this class
    now only covers the shortcuts that must keep yielding to a focused
    slider or label.

    A bare `QSlider` stands in for any slider, as a bare `QLineEdit` does for
    a label: the style popover's own sliders never take focus, so that its
    keys keep working while it is open (TestStylePopoverComposition).
    """

    RED = QColor(255, 0, 0)

    def _overlay(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        return overlay

    def test_tool_letter_does_not_fire_while_a_slider_has_focus(self):
        overlay = self._overlay()
        _focused_slider(overlay)

        QTest.keyClick(overlay, Qt.Key.Key_P)

        assert overlay.bar.active_tool is None

    def test_tool_letter_does_not_fire_while_a_text_label_is_focused(self):
        # A bare QLineEdit stands in for the real text tool's own label
        # editor (`overlay.ink.text_editor.field`, SNX-52) -- this class only cares
        # that *any* QLineEdit having focus suppresses shortcuts, not that
        # it's specifically the one the text tool builds; see
        # TestDrawingTools.test_text_label_focus_also_suppresses_shortcuts
        # for that narrower case.
        overlay = self._overlay()
        label = QLineEdit(overlay)
        label.setFocus()

        QTest.keyClick(overlay, Qt.Key.Key_P)

        assert overlay.bar.active_tool is None

    def test_enter_does_not_copy_or_close_while_a_slider_has_focus(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            output_module, "copy_image_to_clipboard", lambda image: calls.append(image)
        )
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        _focused_slider(overlay)

        QTest.keyClick(overlay, Qt.Key.Key_Return)

        assert calls == []
        assert overlay.isVisible()

    def test_slider_still_handles_its_own_arrow_key_once_focused(self):
        # The other half of the AC: "a slider being nudged with the arrow
        # keys must keep them." Delivered straight to the slider, the way
        # a real key press would once it actually holds focus -- proving
        # OverlayWindow's own suppression above never has to get involved
        # for the slider's own keys to keep working.
        overlay = self._overlay()
        slider = _focused_slider(overlay)
        original = slider.value()

        QTest.keyClick(slider, Qt.Key.Key_Right)

        assert slider.value() == original + slider.singleStep()

    def test_text_label_still_receives_typed_letters_once_focused(self):
        overlay = self._overlay()
        label = QLineEdit(overlay)
        label.setFocus()

        QTest.keyClick(label, "P")

        assert label.text() == "P"


class TestEscapeAndUndoRedoBypassSuppression:
    """SNX-79: Escape stops working once the stroke slider or a label has
    focus, because _shortcuts_suppressed() (SNX-47, see
    TestKeyboardShortcutSuppression above) dropped every shortcut it names
    including Escape. Touching the stroke slider is part of ordinary use, so
    after the first stroke-width change the user had no key left to close
    the overlay. Escape is the way out of a modal, full-screen window and
    must keep working regardless of which child holds focus; undo/redo are
    named in the same acceptance criteria for the same reason.
    """

    RED = QColor(255, 0, 0)

    def _overlay(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_escape_reaches_the_overlay_while_the_stroke_slider_has_focus(self):
        # The point of this test is that a focused slider does not swallow
        # Escape, not which stage Escape is at -- so it presses through to
        # the close rather than asserting on the first press.
        overlay = self._overlay()
        _focused_slider(overlay)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)
        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert not overlay.isVisible()

    def test_escape_abandons_a_focused_label_then_a_further_escape_closes(self):
        overlay = self._overlay()
        overlay.bar.select_tool("text")
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QApplication.processEvents()
        assert overlay.ink.text_editor.field.isVisible()
        QTest.keyClicks(overlay.ink.text_editor.field, "hello")

        QTest.keyClick(overlay, Qt.Key.Key_Escape)  # first stage: abandons the label

        assert overlay.ink.text_editor.field.isHidden()
        assert overlay.ink.marks == ()  # abandoned, not committed as a Text mark
        assert overlay.isVisible()

        QTest.keyClick(overlay, Qt.Key.Key_Escape)  # the selection
        QTest.keyClick(overlay, Qt.Key.Key_Escape)  # nothing left, closes

        assert not overlay.isVisible()

    def test_escape_gets_the_user_out_whether_a_slider_or_a_label_has_focus(self):
        # The acceptance criterion in its own words: focus a slider, then a
        # label, in turn, and Escape must get the user out of the overlay
        # both times.
        overlay = self._overlay()
        _focused_slider(overlay)

        # Pressed until it is out: the claim is that a focused child never
        # swallows Escape, not how many stages Escape has.
        for _ in range(3):
            QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert not overlay.isVisible()

        overlay = self._overlay()
        label = QLineEdit(overlay)
        label.setFocus()

        for _ in range(3):
            QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert not overlay.isVisible()

    def test_undo_still_fires_while_a_slider_has_focus(self):
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(10, 10))
        )
        _focused_slider(overlay)

        QTest.keyClick(overlay, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)

        assert overlay.ink.marks == ()

    def test_redo_still_fires_while_a_slider_has_focus(self):
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(10, 10))
        )
        overlay.ink.undo()
        _focused_slider(overlay)

        QTest.keyClick(
            overlay,
            Qt.Key.Key_Z,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        )

        assert len(overlay.ink.marks) == 1

    def test_tool_letters_stay_suppressed_while_a_slider_has_focus_alongside_escape(self):
        # Guards against a fix that stops suppressing everything rather than
        # carving out just Escape and undo/redo -- the AC is explicit that
        # tool letters must stay suppressed.
        #
        # Asserts the tool does not *change*, rather than that none is
        # armed: the toolbar now opens with the pen already armed, so
        # "nothing is active" stopped being a usable proxy for "the key was
        # swallowed" -- pressing P would leave `active_tool == "pen"`
        # whether it was suppressed or not. Highlighter is a letter the
        # default is not.
        overlay = self._overlay()
        before = overlay.bar.active_tool
        _focused_slider(overlay)

        QTest.keyClick(overlay, Qt.Key.Key_H)

        assert overlay.bar.active_tool == before
        assert overlay.bar.active_tool != "highlighter"

    def test_arrow_key_still_reaches_the_slider_after_the_escape_fix(self):
        overlay = self._overlay()
        slider = _focused_slider(overlay)
        original = slider.value()

        QTest.keyClick(slider, Qt.Key.Key_Right)

        assert slider.value() == original + slider.singleStep()


class TestKeysReachTheOverlayNotItsButtons:
    """The overlay's keys -- Enter, Space, the tool letters -- are its own.
    A button over it that could take focus was handed it as the window
    opened, and then Enter pressed that button: measured on GNOME 46
    Wayland, the close button held focus and Enter closed the snip rather
    than copying it."""

    def test_no_button_over_the_overlay_can_take_focus(self):
        overlay = _styled_overlay()

        buttons = overlay.findChildren(QAbstractButton)

        assert buttons
        assert [b for b in buttons if b.focusPolicy() != Qt.FocusPolicy.NoFocus] == []

    def test_enter_where_focus_really_is_copies_the_snip(self):
        overlay = _styled_overlay(selection=QRect(400, 200, 300, 200))
        overlay.activateWindow()
        QApplication.processEvents()
        QGuiApplication.clipboard().clear()

        QTest.keyClick(QApplication.focusWidget() or overlay, Qt.Key.Key_Return)

        assert QGuiApplication.clipboard().image().size() == QSize(300, 200)

    def test_ctrl_c_copies_the_snip_and_ends_it(self):
        overlay = _styled_overlay(selection=QRect(400, 200, 300, 200))
        overlay.show()
        QGuiApplication.clipboard().clear()

        QTest.keyClick(overlay, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)

        assert QGuiApplication.clipboard().image().size() == QSize(300, 200)
        assert not overlay.isVisible()

    @pytest.mark.parametrize("letter", [Qt.Key.Key_S, Qt.Key.Key_T, Qt.Key.Key_R])
    def test_a_ctrl_chord_does_not_switch_tools(self, letter):
        overlay = _styled_overlay(selection=QRect(400, 200, 300, 200))
        before = overlay.bar.active_tool

        QTest.keyClick(overlay, letter, Qt.KeyboardModifier.ControlModifier)

        assert overlay.bar.active_tool == before

    def test_altgr_brackets_still_step_the_stroke(self):
        # Windows reports AltGr as Ctrl+Alt, and on German and French
        # layouts that is the only way to type [ and ].
        overlay = _styled_overlay(selection=QRect(400, 200, 300, 200))
        overlay.bar.select_tool("pen")
        before = overlay.tools.styles.of("pen").size

        QTest.keyClick(
            overlay,
            Qt.Key.Key_BracketRight,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier,
        )

        assert overlay.tools.styles.of("pen").size == before + 1

    def test_a_hidden_label_hands_focus_back_to_the_overlay(self):
        # Hiding a focused field is what commits it; with no button to take
        # focus on, the overlay itself has to.
        overlay = _styled_overlay()
        overlay.bar.select_tool("text")
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(450, 250))
        QApplication.processEvents()
        QTest.keyClicks(overlay.ink.text_editor.field, "kept")

        overlay.ink.text_editor.field.hide()

        assert overlay.ink.text_editor.field.isHidden()
        assert [mark.text for mark in overlay.ink.marks] == ["kept"]


class TestModeLettersFollowTheRow:
    """With the row collapsed the letters are the bar's tools; with it
    reopened over a selection they are the row's capture modes again.

    They used to be dead in that second state -- the row sat there printing
    R, W, F and A while none of them did anything, because the gate asked
    only whether a selection existed. Reported as "if i make a selection i
    cant hot key to switch to another method".
    """

    def _overlay_with_a_selection(self):
        frame = make_frame(image_size=(400, 300), logical_size=(400, 300))
        overlay = OverlayWindow(frame)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(20, 20, 120, 90))
        return overlay

    def test_reopening_the_row_makes_its_letters_work_again(self):
        overlay = self._overlay_with_a_selection()
        QTest.keyClick(overlay, Qt.Key.Key_Space)      # reopen the row
        assert overlay.chooser.phase == "choosing"

        QTest.keyClick(overlay, Qt.Key.Key_F)          # Full screen

        assert overlay.chooser.mode == "Full screen"

    def test_with_the_row_collapsed_the_letters_are_still_the_tools(self):
        overlay = self._overlay_with_a_selection()
        assert overlay.chooser.phase == "collapsed"
        mode_before = overlay.chooser.mode

        QTest.keyClick(overlay, Qt.Key.Key_R)          # the rectangle tool

        assert overlay.chooser.mode == mode_before, "the row was not on screen"

    def test_escape_closes_the_menu_rather_than_cancelling(self):
        # The chooser reads a bare Escape as cancelling the snip outright,
        # so it is deliberately not forwarded while a selection exists.
        overlay = self._overlay_with_a_selection()
        selection = overlay.selection.rect
        QTest.keyClick(overlay, Qt.Key.Key_Space)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.chooser.menu is None
        assert overlay.selection.rect == selection
        assert overlay.isVisible()
