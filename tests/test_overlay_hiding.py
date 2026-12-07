"""Hide sensitive."""

import threading
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import snipux.output as output_module
from snipux.sensitive import RecognitionFailed, RecognizedWord
from snipux import log, platform
from snipux import setup_desktop
from snipux.shapes import Redact, Blackout
from snipux.overlay import OverlayWindow, sensitivecheck

from overlay_support import (
    BASE_COLOR,
    _close_stray_toplevel_windows,
    _wait_until,
    make_frame,
    qapp,
)


def _settle_sensitive_check(overlay) -> None:
    """Let a Hide sensitive read that is out come back and be applied."""
    _wait_until(lambda: overlay.hiding.check is None)


class TestHideSensitiveText:
    """Hide sensitive: solid boxes over emails, cards and keys, placed when
    a selection is made, driven through a fake recognizer so nothing here
    depends on the machine having OCR.

    The frame is 2x its logical size and sits at a non-zero origin, so a
    box computed in the wrong coordinate space lands visibly in the wrong
    place instead of coincidentally in the right one.
    """

    LOGICAL = (1600, 1000)
    ORIGIN = (-1600, 0)
    SELECTION = QRect(100, 50, 400, 300)

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    @pytest.fixture
    def recognizer(self, monkeypatch):
        """Replaces the platform's text recognition. `words` is what it
        returns, as (text, x, y, w, h) in the recognised image's pixels."""
        state = SimpleNamespace(available=True, calls=[], words=[
            ("Email:", 0, 20, 30, 30),
            ("bob.smith@gmail.com", 40, 20, 200, 30),
        ])
        # Recognition runs on a worker thread. It answers at once unless a
        # test calls `hold()`, and then not until that test calls
        # `release()` -- which is how "while the read is out" is made a
        # state a test can stand in rather than a race it has to win.
        state.answer = threading.Event()
        state.answer.set()
        state.hold = state.answer.clear
        state.release = state.answer.set
        state.wait_for_answer = lambda: state.answer.wait(10)
        current = platform.current

        def recognize_text(image):
            state.calls.append(QImage(image))
            assert state.wait_for_answer(), "the test never released the recogniser"
            return [[RecognizedWord(text, QRectF(x, y, w, h)) for text, x, y, w, h in state.words]]

        monkeypatch.setattr(current, "recognizes_text", lambda: state.available)
        monkeypatch.setattr(current, "text_recognition_unavailable_reason", lambda: "")
        monkeypatch.setattr(current, "recognize_text", recognize_text)
        yield state
        # No worker is left waiting on a test that has ended.
        state.release()

    def _overlay(self, *, hide=True):
        size = self.LOGICAL
        frame = make_frame(
            image_size=(size[0] * 2, size[1] * 2), logical_size=size, logical_origin=self.ORIGIN
        )
        overlay = OverlayWindow(
            frame, monitor_geometries=[QRectF(QPointF(*self.ORIGIN), QSizeF(*size))]
        )
        overlay.chooser.set_hide_sensitive(hide)
        return overlay

    def test_the_box_covers_the_value_in_window_coordinates(self, recognizer):
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        [box] = overlay.ink.marks
        assert isinstance(box, Redact)
        # Image rect (40, 20, 200x30) at 2x, offset by the selection's
        # (100, 50), padded by 2 on every side.
        rect = QRectF(box.start, box.end).normalized()
        pad = sensitivecheck.HIDE_PADDING
        assert rect.left() == pytest.approx(100 + 20 - pad)
        assert rect.top() == pytest.approx(50 + 10 - pad)
        assert rect.width() == pytest.approx(100 + 2 * pad)
        assert rect.height() == pytest.approx(15 + 2 * pad)

    def test_the_label_is_left_visible(self, recognizer):
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert len(overlay.ink.marks) == 1

    def test_the_recognizer_reads_the_selection_at_full_resolution(self, recognizer):
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        [image] = recognizer.calls
        assert (image.width(), image.height()) == (800, 600)

    def test_one_undo_removes_every_box(self, recognizer):
        recognizer.words = [
            ("bob.smith@gmail.com", 40, 20, 200, 30),
            ("sk-ant-" + "api03-Xq7pL2mNvB9cR4tY8wZ1", 40, 80, 300, 30),
            ("192.168.14.201", 40, 140, 150, 30),
        ]
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)
        assert len(overlay.ink.marks) == 3

        overlay.ink.undo()
        assert len(overlay.ink.marks) == 0

    def test_an_instant_copy_already_has_the_value_blacked_out(self, recognizer, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda: False)
        overlay = self._overlay()
        overlay.delivery.on_captured = lambda image, path: None
        overlay.chooser.set_after("instant")

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        [image] = copied
        # Centre of the value, in exported pixels: the recognised rect's own.
        assert image.pixelColor(140, 35) == QColor(0, 0, 0)
        assert image.pixelColor(700, 500) == QColor(BASE_COLOR)

    def _failing(self, recognizer, monkeypatch, reason="text recognition took longer than 5 seconds"):
        def fails(image):
            recognizer.calls.append(QImage(image))
            assert recognizer.wait_for_answer(), "the test never released the recogniser"
            raise RecognitionFailed(reason)

        monkeypatch.setattr(platform.current, "recognize_text", fails)

    def test_a_failed_recognition_says_nothing_was_hidden(self, recognizer, monkeypatch):
        # It came back as "no words", which reads as "nothing sensitive
        # here": the snip went out unredacted and nothing said so.
        self._failing(recognizer, monkeypatch)
        overlay = self._overlay()
        said = []
        monkeypatch.setattr(overlay.notices, "say", lambda icon, text: said.append(text))

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert overlay.ink.marks == ()
        assert said == [
            "Sensitive text was not hidden: text recognition took longer than 5 seconds"
        ]

    def test_a_failure_before_the_overlay_is_on_screen_is_said_once_it_is(
        self, recognizer, monkeypatch
    ):
        # Last region is recognised while the overlay is still being
        # built, when a toast has nowhere to show.
        self._failing(recognizer, monkeypatch)
        overlay = self._overlay()
        overlay.commit_selection(self.SELECTION)
        _settle_sensitive_check(overlay)
        said = []
        monkeypatch.setattr(overlay.notices, "say", lambda icon, text: said.append(text))

        overlay.show()
        try:
            QApplication.processEvents()
        finally:
            overlay.close()

        assert [text for text in said if "was not hidden" in text] == [
            "Sensitive text was not hidden: text recognition took longer than 5 seconds"
        ]

    def test_an_instant_snip_is_not_copied_unhidden_without_being_asked(
        self, recognizer, monkeypatch
    ):
        self._failing(recognizer, monkeypatch)
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda: False)
        overlay = self._overlay()
        overlay.delivery.on_captured = lambda image, path: None
        overlay.chooser.set_after("instant")
        asked = []
        monkeypatch.setattr(
            overlay.hiding, "finish_unhidden_anyway", lambda reason: asked.append(reason) or False
        )

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert asked == ["text recognition took longer than 5 seconds"]
        assert copied == []
        assert overlay.selection.rect is None

    def test_an_instant_snip_goes_ahead_unhidden_when_the_user_says_so(
        self, recognizer, monkeypatch
    ):
        self._failing(recognizer, monkeypatch)
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda: False)
        overlay = self._overlay()
        overlay.delivery.on_captured = lambda image, path: None
        overlay.chooser.set_after("instant")
        monkeypatch.setattr(overlay.hiding, "finish_unhidden_anyway", lambda reason: True)

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert len(copied) == 1

    def test_an_instant_snip_that_was_checked_is_never_questioned(self, recognizer, monkeypatch):
        recognizer.words = [("Deploy", 10, 10, 60, 20)]
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda: False)
        overlay = self._overlay()
        overlay.delivery.on_captured = lambda image, path: None
        overlay.chooser.set_after("instant")
        monkeypatch.setattr(
            overlay.hiding, "finish_unhidden_anyway",
            lambda reason: pytest.fail("asked about a snip that was checked"),
        )

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert len(copied) == 1

    def test_nothing_is_read_when_the_toggle_is_off(self, recognizer):
        overlay = self._overlay(hide=False)

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert recognizer.calls == []
        assert overlay.ink.marks == ()

    def test_nothing_is_read_on_the_record_side(self, recognizer):
        overlay = self._overlay()
        overlay.chooser.set_kind("record")

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert recognizer.calls == []

    def test_nothing_is_read_when_the_platform_cannot(self, recognizer):
        recognizer.available = False
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert recognizer.calls == []
        assert overlay.ink.marks == ()

    def test_ordinary_text_adds_nothing_and_no_history(self, recognizer):
        recognizer.words = [("Deploy", 10, 10, 60, 20), ("finished", 80, 10, 70, 20)]
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert overlay.ink.marks == ()
        assert not overlay.ink.store.can_undo

    def test_selecting_the_same_text_again_does_not_stack_duplicate_boxes(self, recognizer):
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)
        overlay.commit_selection(self.SELECTION)
        _settle_sensitive_check(overlay)

        assert len(overlay.ink.marks) == 1

    def test_the_same_value_found_by_both_reads_is_one_box_covering_both(self, recognizer):
        # Recognition reads small selections at two sizes; both usually
        # find the same words, a pixel or two apart.
        recognizer.words = [
            ("bob.smith@gmail.com", 40, 20, 200, 30),
            ("bob.smith@gmail.com", 42, 22, 204, 30),
        ]
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        [box] = overlay.ink.marks
        rect = QRectF(box.start, box.end).normalized()
        pad = sensitivecheck.HIDE_PADDING
        assert rect.left() == pytest.approx(100 + 20 - pad)
        assert rect.right() == pytest.approx(100 + 123 + pad)

    def test_different_values_side_by_side_stay_separate(self, recognizer):
        recognizer.words = [
            ("bob.smith@gmail.com", 40, 20, 200, 30),
            ("192.168.14.201", 260, 20, 150, 30),
        ]
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert len(overlay.ink.marks) == 2

    def test_it_says_how_many_it_hid(self, recognizer):
        recognizer.words = [
            ("bob.smith@gmail.com", 40, 20, 200, 30),
            ("192.168.14.201", 40, 140, 150, 30),
        ]
        overlay = self._overlay()
        said = []
        overlay.notices.say = lambda icon, text: said.append(text)

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert said == ["Hid 2 items"]

    def test_a_recalled_last_region_is_scanned_too(self, recognizer):
        # Last region pre-selects without committing, so without its own
        # scan the two toggles together would hide nothing at all.
        setup_desktop.save_last_region((-1500, 50, 400, 300))
        overlay = self._overlay()
        overlay.chooser.set_reuse_last_region(True)

        overlay.last_region.preselect()
        _settle_sensitive_check(overlay)

        assert overlay.selection.rect == self.SELECTION
        assert len(overlay.ink.marks) == 1

    def test_a_word_from_the_users_own_list_is_blacked_out(self, recognizer):
        # Nothing about "Acme Corporation" looks sensitive; it is hidden
        # because this user said it is.
        setup_desktop.save_hide_list(["Acme Corporation"], [], [])
        recognizer.words = [("Acme", 40, 20, 90, 30), ("Corporation", 140, 20, 200, 30)]
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        assert len(overlay.ink.marks) == 1

    def test_a_label_from_the_users_own_list_hides_its_value(self, recognizer):
        setup_desktop.save_hide_list([], ["Employee ID"], [])
        recognizer.words = [
            ("Employee", 40, 20, 90, 30), ("ID:", 140, 20, 40, 30), ("44821", 190, 20, 70, 30),
        ]
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        [box] = overlay.ink.marks
        # The value only: 190/2 + the selection's own x, less the padding.
        assert QRectF(box.start, box.end).normalized().left() == pytest.approx(
            self.SELECTION.x() + 95 - sensitivecheck.HIDE_PADDING
        )

    def test_an_edit_takes_effect_on_the_next_capture(self, recognizer):
        recognizer.words = [("Acme", 40, 20, 90, 30)]
        overlay = self._overlay()
        overlay.commit_selection(self.SELECTION)
        _settle_sensitive_check(overlay)
        assert overlay.ink.marks == ()

        setup_desktop.save_hide_list(["Acme"], [], [])
        again = self._overlay()
        again.commit_selection(self.SELECTION)
        _settle_sensitive_check(again)

        assert len(again.ink.marks) == 1

    def test_an_empty_list_changes_nothing(self, recognizer):
        setup_desktop.save_hide_list([], [], [])
        overlay = self._overlay()

        overlay.commit_selection(self.SELECTION)

        _settle_sensitive_check(overlay)

        # The fixture's own words: the built-in email rule, and nothing else.
        assert len(overlay.ink.marks) == 1

    def test_an_unreadable_list_never_fails_the_capture(self, recognizer, monkeypatch):
        monkeypatch.setattr(
            setup_desktop, "load_hide_list",
            lambda *a, **k: (_ for _ in ()).throw(OSError("unreadable")),
        )
        overlay = self._overlay()

        with pytest.raises(OSError):
            setup_desktop.load_hide_list()
        # The capture itself must still finish: the loader is the only thing
        # allowed to know the file is broken.
        overlay.commit_selection(self.SELECTION)
        _settle_sensitive_check(overlay)

    def test_the_toggle_is_seeded_from_and_saved_to_config(self, recognizer):
        setup_desktop.save_hide_sensitive(True)
        overlay = OverlayWindow(make_frame())
        assert overlay.chooser.hide_sensitive is True

        QTest.mouseClick(overlay.chooser.row.hide_flag, Qt.MouseButton.LeftButton)

        assert setup_desktop.load_hide_sensitive() is False

    def test_the_toggle_is_greyed_when_the_platform_cannot_read_text(self, monkeypatch):
        current = platform.current
        monkeypatch.setattr(current, "recognizes_text", lambda: False)
        monkeypatch.setattr(current, "text_recognition_unavailable_reason", lambda: "Windows only for now")

        overlay = OverlayWindow(make_frame())

        assert overlay.chooser.hide_sensitive_available is False
        overlay.chooser._on_control_hovered(overlay.chooser.row.hide_flag, True)
        assert overlay.chooser.hint.text == "Windows only for now"

    # -- the read happens off the UI thread ---------------------------------

    def _shown(self, overlay):
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def _copies(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda: False)
        return copied

    def test_committing_does_not_wait_for_the_text_to_be_read(self, recognizer):
        recognizer.hold()
        overlay = self._overlay()

        # Returning at all is the point: the recogniser has not answered.
        overlay.commit_selection(self.SELECTION)

        assert overlay.ink.marks == ()
        recognizer.release()
        _settle_sensitive_check(overlay)
        assert len(overlay.ink.marks) == 1

    def test_it_says_it_is_checking_until_the_read_comes_back(self, recognizer):
        recognizer.hold()
        overlay = self._shown(self._overlay())

        overlay.commit_selection(self.SELECTION)

        assert overlay.notices.toast.isVisible()
        assert overlay.notices.toast._text_label.text() == "Checking for sensitive text\u2026"
        # It stays for as long as the read does, not for a toast's few seconds.
        assert not overlay.notices.toast._timer.isActive()
        recognizer.release()
        _settle_sensitive_check(overlay)
        assert overlay.notices.toast._text_label.text() == "Hid 1 item"
        overlay.close()

    def test_the_checking_notice_goes_when_nothing_needed_hiding(self, recognizer):
        recognizer.words = [("Deploy", 10, 10, 60, 20)]
        recognizer.hold()
        overlay = self._shown(self._overlay())
        overlay.commit_selection(self.SELECTION)
        assert overlay.notices.toast.isVisible()

        recognizer.release()
        _settle_sensitive_check(overlay)

        assert not overlay.notices.toast.isVisible()
        overlay.close()

    def test_a_check_begun_before_the_overlay_is_on_screen_is_said_once_it_is(
        self, recognizer
    ):
        recognizer.hold()
        overlay = self._overlay()
        overlay.commit_selection(self.SELECTION)

        self._shown(overlay)

        assert overlay.notices.toast._text_label.text() == "Checking for sensitive text\u2026"
        overlay.close()

    def test_an_instant_snip_is_not_copied_until_its_check_comes_back(
        self, recognizer, monkeypatch
    ):
        copied = self._copies(monkeypatch)
        recognizer.hold()
        overlay = self._shown(self._overlay())
        overlay.delivery.on_captured = lambda image, path: None
        overlay.chooser.set_after("instant")

        overlay.commit_selection(self.SELECTION)

        assert copied == []
        assert overlay.isVisible()
        recognizer.release()
        _settle_sensitive_check(overlay)
        [image] = copied
        assert image.pixelColor(140, 35) == QColor(0, 0, 0)
        assert not overlay.isVisible()

    @pytest.mark.parametrize("press", ["copy button", "enter", "ctrl+c"])
    def test_a_copy_asked_for_during_the_check_waits_for_the_boxes(
        self, recognizer, monkeypatch, press
    ):
        copied = self._copies(monkeypatch)
        recognizer.hold()
        overlay = self._shown(self._overlay())
        overlay.delivery.on_captured = lambda image, path: None
        overlay.commit_selection(self.SELECTION)

        if press == "copy button":
            overlay.bar.copyRequested.emit()
        elif press == "enter":
            QTest.keyClick(overlay, Qt.Key.Key_Return)
        else:
            QTest.keyClick(overlay, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)

        assert copied == []
        assert overlay.isVisible()
        recognizer.release()
        _settle_sensitive_check(overlay)
        [image] = copied
        assert image.pixelColor(140, 35) == QColor(0, 0, 0)
        assert not overlay.isVisible()

    def test_a_save_asked_for_during_the_check_waits_for_the_boxes(
        self, recognizer, monkeypatch, tmp_path
    ):
        folder = tmp_path / "snips"
        monkeypatch.setattr(setup_desktop, "load_save_folder", lambda *a, **k: folder)
        recognizer.hold()
        overlay = self._shown(self._overlay())
        saved = []
        overlay.delivery.on_captured = lambda image, path, **facts: saved.append((image, path))
        overlay.commit_selection(self.SELECTION)

        overlay.bar.saveRequested.emit()

        assert saved == [] and not folder.exists()
        recognizer.release()
        _settle_sensitive_check(overlay)
        _wait_until(lambda: saved)
        [(image, path)] = saved
        assert path is not None and path.exists()
        assert image.pixelColor(140, 35) == QColor(0, 0, 0)

    def test_a_pin_asked_for_during_the_check_waits_for_the_boxes(self, recognizer):
        recognizer.hold()
        pinned = []
        overlay = self._shown(self._overlay())
        overlay.delivery.on_pin_requested = lambda image, rect: pinned.append(QImage(image))
        overlay.commit_selection(self.SELECTION)

        overlay.bar.pinRequested.emit()

        assert pinned == []
        recognizer.release()
        _settle_sensitive_check(overlay)
        [image] = pinned
        assert image.pixelColor(140, 35) == QColor(0, 0, 0)

    def test_a_copy_held_for_a_check_that_fails_is_not_made(self, recognizer, monkeypatch):
        # The bar is still there with the notice above it: pressing Copy
        # again, having read why nothing was hidden, is the user's yes.
        self._failing(recognizer, monkeypatch)
        copied = self._copies(monkeypatch)
        recognizer.hold()
        overlay = self._shown(self._overlay())
        overlay.commit_selection(self.SELECTION)
        overlay.bar.copyRequested.emit()

        recognizer.release()
        _settle_sensitive_check(overlay)

        assert copied == []
        assert overlay.isVisible()
        assert "was not hidden" in overlay.notices.toast._text_label.text()
        overlay.bar.copyRequested.emit()
        assert len(copied) == 1

    def test_escape_during_the_check_cancels_the_snip(self, recognizer, monkeypatch):
        copied = self._copies(monkeypatch)
        recognizer.hold()
        overlay = self._shown(self._overlay())
        overlay.delivery.on_captured = lambda image, path: pytest.fail("a cancelled snip was captured")
        overlay.chooser.set_after("instant")
        overlay.commit_selection(self.SELECTION)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert not overlay.isVisible()
        # The read comes back to a window that has gone, and changes nothing.
        recognizer.release()
        _settle_sensitive_check(overlay)
        assert copied == []
        assert overlay.ink.marks == ()

    def test_a_second_commit_during_a_check_starts_no_second_recognition(self, recognizer):
        recognizer.hold()
        overlay = self._overlay()
        overlay.commit_selection(self.SELECTION)
        _wait_until(lambda: len(recognizer.calls) == 1)

        overlay.commit_selection(self.SELECTION)

        assert len(recognizer.calls) == 1
        recognizer.release()
        _settle_sensitive_check(overlay)
        assert len(recognizer.calls) == 1
        assert len(overlay.ink.marks) == 1

    def test_another_selection_committed_during_a_check_is_read_after_it(self, recognizer):
        recognizer.hold()
        overlay = self._overlay()
        overlay.commit_selection(self.SELECTION)
        _wait_until(lambda: len(recognizer.calls) == 1)
        elsewhere = QRect(600, 400, 400, 300)

        overlay.commit_selection(elsewhere)

        # Never two at once: the second waits for the first to come back.
        assert len(recognizer.calls) == 1
        recognizer.release()
        _settle_sensitive_check(overlay)
        assert len(recognizer.calls) == 2
        # Only the selection still on screen got boxes: the first read's
        # answer was for pixels nobody is looking at any more.
        [box] = overlay.ink.marks
        assert QRectF(elsewhere).contains(QRectF(box.start, box.end).normalized())

    def test_a_recogniser_that_breaks_is_reported_like_one_that_fails(
        self, recognizer, monkeypatch
    ):
        # An answer has to come back whatever happens in the worker, or the
        # overlay would hold the snip waiting for one for ever.
        def breaks(image):
            raise ValueError("not what recognition is supposed to raise")

        monkeypatch.setattr(platform.current, "recognize_text", breaks)
        monkeypatch.setattr(log, "note", lambda text: None)
        overlay = self._overlay()
        said = []
        monkeypatch.setattr(overlay.notices, "say", lambda icon, text: said.append(text))

        overlay.commit_selection(self.SELECTION)
        _settle_sensitive_check(overlay)

        assert overlay.ink.marks == ()
        assert said == ["Sensitive text was not hidden: text recognition stopped unexpectedly"]

    # -- a selection that is not the one that was read ----------------------

    def _read(self, overlay, rect=None):
        overlay.commit_selection(self.SELECTION if rect is None else rect)
        _settle_sensitive_check(overlay)

    def test_a_copy_after_the_frame_grew_reads_what_it_took_in(self, recognizer, monkeypatch):
        copied = self._copies(monkeypatch)
        overlay = self._shown(self._overlay())
        overlay.delivery.on_captured = lambda image, path: None
        recognizer.words = []
        self._read(overlay)
        recognizer.words = [("bob.smith@gmail.com", 40, 20, 200, 30)]
        grown = self.SELECTION.adjusted(0, 0, 100, 100)
        overlay.set_selection(grown)

        overlay.bar.copyRequested.emit()

        assert copied == []
        _settle_sensitive_check(overlay)
        assert (recognizer.calls[-1].width(), recognizer.calls[-1].height()) == (1000, 800)
        [image] = copied
        assert image.pixelColor(140, 35) == QColor(0, 0, 0)

    def test_a_nudge_past_what_was_read_is_read_before_it_is_copied(
        self, recognizer, monkeypatch
    ):
        copied = self._copies(monkeypatch)
        overlay = self._shown(self._overlay())
        overlay.delivery.on_captured = lambda image, path: None
        self._read(overlay)
        QTest.keyClick(overlay, Qt.Key.Key_Right)

        QTest.keyClick(overlay, Qt.Key.Key_Return)

        assert copied == []
        _settle_sensitive_check(overlay)
        assert len(recognizer.calls) == 2
        assert len(copied) == 1

    def test_a_frame_made_smaller_is_not_read_again(self, recognizer, monkeypatch):
        copied = self._copies(monkeypatch)
        overlay = self._shown(self._overlay())
        overlay.delivery.on_captured = lambda image, path: None
        self._read(overlay)
        overlay.set_selection(self.SELECTION.adjusted(10, 10, -10, -10))

        overlay.bar.copyRequested.emit()

        assert len(copied) == 1
        assert len(recognizer.calls) == 1

    def test_dragging_an_edge_out_shows_the_new_boxes_before_any_copy(self, recognizer):
        overlay = self._shown(self._overlay())
        recognizer.words = []
        self._read(overlay)
        recognizer.words = [("bob.smith@gmail.com", 40, 20, 200, 30)]
        edge = QPoint(self.SELECTION.x() + 400, self.SELECTION.y() + 150)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=edge)
        QTest.mouseMove(overlay, edge + QPoint(60, 0))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=edge + QPoint(60, 0))

        assert len(recognizer.calls) <= 2
        _settle_sensitive_check(overlay)
        assert len(recognizer.calls) == 2
        assert len(overlay.ink.marks) == 1
        overlay.close()

    def test_a_copy_waiting_on_a_read_waits_on_the_next_when_the_frame_grows(
        self, recognizer, monkeypatch
    ):
        copied = self._copies(monkeypatch)
        recognizer.hold()
        overlay = self._shown(self._overlay())
        overlay.delivery.on_captured = lambda image, path: None
        overlay.commit_selection(self.SELECTION)
        overlay.bar.copyRequested.emit()
        overlay.set_selection(self.SELECTION.adjusted(0, 0, 100, 100))

        recognizer.release()
        _wait_until(lambda: copied)

        assert len(recognizer.calls) == 2
        assert (copied[0].width(), copied[0].height()) == (1000, 800)

    def test_a_grown_frame_costs_nothing_with_the_toggle_off(self, recognizer, monkeypatch):
        copied = self._copies(monkeypatch)
        overlay = self._shown(self._overlay(hide=False))
        overlay.delivery.on_captured = lambda image, path: None
        overlay.commit_selection(self.SELECTION)
        overlay.set_selection(self.SELECTION.adjusted(0, 0, 100, 100))

        overlay.bar.copyRequested.emit()

        assert recognizer.calls == []
        assert len(copied) == 1

    @pytest.mark.parametrize("take_off", ["undo", "erase"])
    def test_a_box_the_user_took_off_is_not_put_back_by_the_next_read(
        self, recognizer, monkeypatch, take_off
    ):
        copied = self._copies(monkeypatch)
        overlay = self._shown(self._overlay())
        overlay.delivery.on_captured = lambda image, path: None
        self._read(overlay)
        [box] = overlay.ink.marks
        if take_off == "undo":
            overlay.ink.undo()
        else:
            overlay.ink.erase_at((box.start + box.end) / 2)
        assert overlay.ink.marks == ()
        # The same words a pixel off, as two reads of one value land.
        recognizer.words = [("bob.smith@gmail.com", 42, 21, 200, 30)]
        overlay.set_selection(self.SELECTION.adjusted(0, 0, 100, 100))

        overlay.bar.copyRequested.emit()
        _settle_sensitive_check(overlay)

        assert overlay.ink.marks == ()
        assert len(copied) == 1

    def test_a_failed_read_of_the_grown_frame_is_not_repeated_for_ever(
        self, recognizer, monkeypatch
    ):
        copied = self._copies(monkeypatch)
        overlay = self._shown(self._overlay())
        overlay.delivery.on_captured = lambda image, path: None
        self._read(overlay)
        self._failing(recognizer, monkeypatch)
        overlay.set_selection(self.SELECTION.adjusted(0, 0, 100, 100))
        overlay.bar.copyRequested.emit()
        _settle_sensitive_check(overlay)
        assert copied == []

        overlay.bar.copyRequested.emit()

        assert len(copied) == 1
        assert len(recognizer.calls) == 2

    # -- the switch, after the selection ------------------------------------

    def test_turning_it_on_reads_the_selection_already_made(self, recognizer):
        overlay = self._shown(self._overlay(hide=False))
        overlay.commit_selection(self.SELECTION)

        overlay.chooser.hideSensitiveChanged.emit(not overlay.chooser.hide_sensitive)
        assert recognizer.calls == []
        overlay.chooser.set_hide_sensitive(True)
        overlay.chooser.hideSensitiveChanged.emit(True)
        _settle_sensitive_check(overlay)

        assert len(overlay.ink.marks) == 1
        overlay.close()

    def test_turning_it_on_with_nothing_selected_reads_nothing(self, recognizer):
        overlay = self._shown(self._overlay(hide=False))

        overlay.chooser.set_hide_sensitive(True)
        overlay.chooser.hideSensitiveChanged.emit(True)

        assert overlay.hiding.check is None
        assert recognizer.calls == []
        overlay.close()

    def test_turning_it_off_lets_a_waiting_copy_go(self, recognizer, monkeypatch):
        copied = self._copies(monkeypatch)
        recognizer.hold()
        overlay = self._shown(self._overlay())
        overlay.delivery.on_captured = lambda image, path: None
        overlay.commit_selection(self.SELECTION)
        overlay.bar.copyRequested.emit()

        overlay.chooser.set_hide_sensitive(False)
        overlay.chooser.hideSensitiveChanged.emit(False)

        assert len(copied) == 1
        recognizer.release()

    # -- Esc ----------------------------------------------------------------

    def test_escape_discards_the_ink_and_keeps_the_boxes(self, recognizer):
        overlay = self._shown(self._overlay())
        self._read(overlay)
        [box] = overlay.ink.marks
        overlay.ink.add(Blackout(
            colour=QColor("#000000"), stroke_width=4,
            start=QPointF(200, 200), end=QPointF(260, 260),
        ))

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.ink.marks == (box,)
        assert overlay.selection.rect == self.SELECTION
        # One undo still takes it away, as it does before Esc.
        overlay.ink.undo()
        assert overlay.ink.marks == ()
        overlay.close()

    def test_escape_with_only_boxes_showing_steps_back(self, recognizer):
        overlay = self._shown(self._overlay())
        self._read(overlay)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.selection.rect is None
        overlay.close()

    def test_escape_over_ink_during_a_second_read_does_not_lose_the_snip(self, recognizer):
        overlay = self._shown(self._overlay())
        self._read(overlay)
        overlay.ink.add(Blackout(
            colour=QColor("#000000"), stroke_width=4,
            start=QPointF(200, 200), end=QPointF(260, 260),
        ))
        recognizer.hold()
        overlay.set_selection(self.SELECTION.adjusted(0, 0, 50, 50))
        overlay.hiding.read_reframed()

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.isVisible()
        recognizer.release()
        _settle_sensitive_check(overlay)
        overlay.close()

    # -- Enter and Ctrl+C before anything is chosen -------------------------

    @pytest.mark.parametrize("press", ["enter", "ctrl+c"])
    def test_a_key_over_a_hovered_window_takes_it_like_a_click_would(
        self, recognizer, monkeypatch, press
    ):
        copied = self._copies(monkeypatch)
        overlay = self._shown(self._overlay())
        overlay.delivery.on_captured = lambda image, path: None
        overlay.picking.window_armed = True
        overlay.set_selection(self.SELECTION)

        if press == "enter":
            QTest.keyClick(overlay, Qt.Key.Key_Return)
        else:
            QTest.keyClick(overlay, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)

        assert copied == []
        assert not overlay.picking.window_armed
        _settle_sensitive_check(overlay)
        [image] = copied
        assert image.pixelColor(140, 35) == QColor(0, 0, 0)

    def test_enter_over_a_hovered_window_with_instant_copies_once(
        self, recognizer, monkeypatch
    ):
        copied = self._copies(monkeypatch)
        overlay = self._shown(self._overlay(hide=False))
        overlay.delivery.on_captured = lambda image, path: None
        overlay.chooser.set_after("instant")
        overlay.picking.window_armed = True
        overlay.set_selection(self.SELECTION)

        QTest.keyClick(overlay, Qt.Key.Key_Return)

        assert len(copied) == 1

    @pytest.mark.parametrize("press", ["enter", "ctrl+c"])
    def test_a_key_in_the_middle_of_a_drag_copies_nothing(self, recognizer, monkeypatch, press):
        copied = self._copies(monkeypatch)
        overlay = self._shown(self._overlay(hide=False))
        overlay.delivery.on_captured = lambda image, path: None
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))

        if press == "enter":
            QTest.keyClick(overlay, Qt.Key.Key_Return)
        else:
            QTest.keyClick(overlay, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)

        assert copied == []
        assert overlay.isVisible()
        overlay.close()
