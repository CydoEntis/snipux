"""Where a finished snip goes."""

import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from pathlib import Path
import snipux.output as output_module
from snipux import platform
from snipux import setup_desktop
from snipux.design import tokens
from snipux.shapes import Redact, Rectangle
from snipux.overlay import OverlayWindow

from overlay_support import (
    _FakeWindowProvider,
    _close_stray_toplevel_windows,
    _wait_until,
    make_frame,
    pixel,
    qapp,
)


class TestCopy:
    """SNX-39: fixes the real bug where the clipboard was written once, on
    open, before any annotation existed -- `copy()` must flatten whatever
    is in `ink.marks` at the moment it's called.
    """

    RED = QColor(255, 0, 0)

    def _overlay(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        return overlay

    def test_copy_puts_the_flattened_selection_on_the_clipboard(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            output_module, "copy_image_to_clipboard", lambda image: calls.append(image)
        )
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=6, start=QPointF(20, 20), end=QPointF(80, 80))
        )

        overlay.delivery.copy()

        assert len(calls) == 1
        copied = calls[0]
        assert isinstance(copied, QImage)
        assert pixel(copied, 20, 50) == self.RED  # the rectangle's left border

    def test_copy_after_annotation_reflects_marks_made_since_open(self, monkeypatch):
        # The bug this ticket fixes: a real editor Editor copied the raw
        # capture exactly once in __init__. Calling copy() a second time,
        # after a mark lands, must pick that mark up -- not still show
        # whatever was on the clipboard when the overlay first opened.
        calls = []
        monkeypatch.setattr(
            output_module, "copy_image_to_clipboard", lambda image: calls.append(image)
        )
        overlay = self._overlay()

        overlay.delivery.copy()  # nothing drawn yet
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=6, start=QPointF(20, 20), end=QPointF(80, 80))
        )
        overlay.delivery.copy()  # after annotation

        assert len(calls) == 2
        before, after = calls
        assert pixel(before, 20, 50) != self.RED
        assert pixel(after, 20, 50) == self.RED


class TestSave:
    """SNX-39: save writes a timestamped PNG under ~/Pictures/snipux,
    creating that directory when it doesn't exist -- unlike
    `app.save_image`'s own bare-~/Pictures default, which editor's
    still-existing Editor keeps using.
    """

    RED = QColor(255, 0, 0)

    def _overlay(self, size=(50, 50)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, *size))
        return overlay

    def test_save_writes_under_pictures_snipux_and_creates_the_directory(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        target_dir = tmp_path / "Pictures" / "snipux"
        assert not target_dir.exists()
        overlay = self._overlay()

        path = overlay.delivery.save()

        assert path.parent == target_dir
        assert path.exists()
        assert QImage(str(path)).size() == overlay.delivery.rendered_image().size()

    def test_save_flattens_the_marks_present_at_call_time(self, monkeypatch, tmp_path):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=6, start=QPointF(5, 5), end=QPointF(40, 40))
        )

        path = overlay.delivery.save()

        saved = QImage(str(path))
        assert pixel(saved, 5, 20) == self.RED  # the rectangle's left border


class TestInstantCapture:
    """`instant` finishes the snip the moment the selection is made --
    no overlay to dismiss, no button to press.

    The other two answers to "then" both leave the frozen frame up; this
    is the only one that ends the session itself, so what it must never do
    is end it early. A live drag calls `set_selection` on every mouse
    move, and finishing on the first pixel of one is not instant capture,
    it is a broken drag.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay(self, outcome="instant", size=(800, 600)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(
            frame, geometry_provider=_FakeWindowProvider(QRectF(30, 30, 200, 150))
        )
        overlay.setGeometry(0, 0, *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.chooser.set_after(outcome)
        return overlay

    def _drag(self, overlay, start, end):
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(overlay, QPoint((start.x() + end.x()) // 2, (start.y() + end.y()) // 2))
        QTest.mouseMove(overlay, end)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)

    def test_a_region_drag_copies_and_closes_on_release(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay = self._overlay()

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert len(copied) == 1
        assert copied[0].size() == QSize(300, 250)
        assert not overlay.isVisible()

    def test_nothing_is_copied_part_way_through_the_drag(self, monkeypatch):
        # The whole reason this hangs off a commit funnel and not
        # `set_selection`, which runs on every move of a live drag.
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay = self._overlay()

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
        QTest.mouseMove(overlay, QPoint(250, 220))
        QTest.mouseMove(overlay, QPoint(400, 350))

        assert copied == []
        assert overlay.isVisible()

    def test_a_drag_too_small_to_commit_copies_nothing(self, monkeypatch):
        # Below the 16x16 floor is a discarded misfire, not a snip -- and
        # a misfire that copied the screen and vanished would be the worst
        # possible reading of "instant".
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay = self._overlay()

        self._drag(overlay, QPoint(100, 100), QPoint(105, 104))

        assert copied == []
        assert overlay.isVisible()

    def test_picking_a_window_copies_it_immediately(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay = self._overlay()
        overlay.chooser.set_mode("Window")

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))

        assert len(copied) == 1
        assert not overlay.isVisible()

    def test_full_screen_copies_without_a_click_at_all(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay = self._overlay()

        overlay.chooser.set_mode("Full screen")

        assert len(copied) == 1
        assert not overlay.isVisible()

    def test_edit_leaves_the_frame_up_with_the_bar_on_it(self, monkeypatch):
        # The default, and the behaviour every version before this had.
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay = self._overlay(outcome="edit")

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert copied == []
        assert overlay.isVisible()
        assert overlay.bar.isVisibleTo(overlay)

    def test_review_leaves_the_frame_up_too(self, monkeypatch):
        # `review` is about what opens *after* the overlay, so the overlay
        # itself behaves exactly as `edit` does.
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay = self._overlay(outcome="review")

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert copied == []
        assert overlay.isVisible()

    def test_it_reports_the_capture_the_same_way_copy_always_has(self, monkeypatch):
        # `app` opens the review window off this hook; instant is the
        # ordinary Copy path, so it reports like one.
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", lambda image: None)
        reported = []
        frame = make_frame(image_size=(800, 600), logical_size=(800, 600))
        overlay = OverlayWindow(
            frame, on_captured=lambda image, path: reported.append((image, path))
        )
        overlay.setGeometry(0, 0, 800, 600)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.chooser.set_after("instant")

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert len(reported) == 1
        assert reported[0][1] is None, "nothing was written to disk"

    def test_instant_saves_setting_writes_a_file_instead_of_copying(self, monkeypatch, tmp_path):
        # SNX-111 AC: kept, and honoured -- Instant can now be asked to
        # save without copying, which is the "Save silently" destination
        # the old three-way menu (review/clip/file) lost when `clip` and
        # `file` were collapsed into today's single `instant`.
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda *a, **k: True)
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay = self._overlay()

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert copied == [], "the whole point is that it does not also copy"
        assert (tmp_path / "Pictures" / "snipux").exists()
        assert not overlay.isVisible()


class TestTheDestinationIsRemembered:
    """Last used wins. The handoff made the chooser and the split action's
    caret one-snip overrides that never wrote back, and that read as the
    control being ignored -- pick Copy, take the snip, and the next one is
    back on Open.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay(self) -> OverlayWindow:
        frame = make_frame(image_size=(800, 600), logical_size=(800, 600))
        overlay = OverlayWindow(frame)
        overlay.setGeometry(0, 0, 800, 600)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_choosing_a_destination_stores_it(self):
        overlay = self._overlay()

        overlay.chooser.set_after("save")

        assert setup_desktop.load_after_capture() == "save"

    def test_the_next_overlay_opens_on_it(self):
        first = self._overlay()
        first.chooser.set_after("save")

        assert self._overlay().outcome == "save"

    def test_the_carets_choice_is_stored_too(self, monkeypatch):
        # The control actually reached for in the report.
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", lambda image: None)
        overlay = self._overlay()
        overlay.chooser.set_after("review")
        overlay.set_selection(QRect(100, 100, 300, 250))

        overlay.destinations._choose("Copy")

        assert setup_desktop.load_after_capture() == "edit"

    def test_seeding_from_settings_is_not_mistaken_for_a_choice(self):
        # Adopting what is already stored must not write it straight back,
        # or every overlay opened would look like a fresh decision.
        written = []
        original = setup_desktop.save_after_capture
        try:
            setup_desktop.save_after_capture = lambda *a, **k: written.append(a)
            self._overlay()
        finally:
            setup_desktop.save_after_capture = original

        assert written == []

    def test_the_record_side_keeps_its_own_answer(self):
        # `after` on the record side is a different vocabulary with its own
        # stored key -- writing one into the other would seed the stills
        # chooser from a value its own menu cannot show.
        overlay = self._overlay()
        overlay.chooser.set_kind("record")

        overlay.chooser.set_after("open")

        assert setup_desktop.load_recording_after() == "open"
        assert setup_desktop.load_after_capture() == tokens.AFTER_DEFAULT


class TestTheDestinationMenuChangesTheDestination:
    """Picking a destination from the split action's caret has to change
    what actually happens to the snip, not just what the button says.

    `app.delivery.on_captured` reads `OverlayWindow.outcome` -- the *chooser's*
    destination -- to decide whether the review window opens. So a caret
    that re-faced the button without telling the chooser left the old
    destination in force, and the menu looked broken while behaving
    exactly as written.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay(self, monkeypatch, tmp_path, after: str) -> OverlayWindow:
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", lambda image: None)
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        frame = make_frame(image_size=(800, 600), logical_size=(800, 600))
        overlay = OverlayWindow(frame)
        overlay.setGeometry(0, 0, 800, 600)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        # The chooser said "open the review window" before the snip, which
        # is what puts `Open` on the split button's face.
        overlay.chooser.set_after(after)
        overlay.set_selection(QRect(100, 100, 300, 250))
        return overlay

    def test_the_face_starts_as_the_chooser_left_it(self, monkeypatch, tmp_path):
        overlay = self._overlay(monkeypatch, tmp_path, "review")

        assert overlay.bar.destination() == "Open"

    def test_choosing_copy_stops_the_review_window_opening(self, monkeypatch, tmp_path):
        # The reported bug: "cant seem to change the option here? it just
        # always open it in the editor." Copy went to the clipboard *and*
        # the review window opened anyway, because `outcome` still said
        # review.
        overlay = self._overlay(monkeypatch, tmp_path, "review")
        seen = []
        overlay.delivery.on_captured = lambda image, path: seen.append(overlay.outcome)

        overlay.destinations._choose("Copy")

        assert seen == ["edit"], "the snip finished still claiming review"

    def test_choosing_save_stops_the_review_window_opening(self, monkeypatch, tmp_path):
        overlay = self._overlay(monkeypatch, tmp_path, "review")
        seen = []
        # A save reports once its file is written, after the overlay has
        # closed, and says itself what the snip was headed for.
        overlay.delivery.on_captured = lambda image, path, outcome, save_error: seen.append(outcome)

        overlay.destinations._choose("Save")
        _wait_until(lambda: seen)

        assert seen == ["save"]

    def test_choosing_open_still_asks_for_the_review_window(self, monkeypatch, tmp_path):
        # The other direction, from a chooser that did *not* ask for it.
        overlay = self._overlay(monkeypatch, tmp_path, "instant")
        seen = []
        overlay.delivery.on_captured = lambda image, path, outcome, save_error: seen.append(outcome)

        overlay.destinations._choose("Open")
        _wait_until(lambda: seen)

        assert seen == ["review"]

    def test_the_face_follows_the_choice(self, monkeypatch, tmp_path):
        overlay = self._overlay(monkeypatch, tmp_path, "review")

        overlay.destinations._choose("Save")

        assert overlay.bar.destination() == "Save"

    def test_the_caret_opens_the_menu(self, monkeypatch, tmp_path):
        # The other half of "cannot change the option": if the caret never
        # opened a menu there would be nothing to pick from in the first
        # place.
        overlay = self._overlay(monkeypatch, tmp_path, "review")
        action = overlay.bar._action

        QTest.mouseClick(
            action,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(action.width() - 8, action.height() // 2),
        )

        menu = overlay.destinations.menu
        assert menu is not None and menu.isVisible()
        menu.close()

    def test_pressing_the_face_is_not_the_caret(self, monkeypatch, tmp_path):
        # The seam has to actually separate the two halves, or every
        # attempt to open the menu fires the destination instead -- which
        # would read as "it just always opens it in the editor" too.
        overlay = self._overlay(monkeypatch, tmp_path, "review")
        action = overlay.bar._action
        fired = []
        overlay.bar.openRequested.connect(lambda: fired.append("open"))

        QTest.mouseClick(
            action,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(8, action.height() // 2),
        )

        assert fired == ["open"]


class TestPinDestination:
    """SNX-83: Pin joins Copy/Save/Open as a fourth ending on the
    destination menu -- `OverlayWindow.delivery.pin_and_close`/`destinations.open_menu`.
    """

    def _overlay(self, size=(800, 600), selection=QRect(100, 100, 300, 250)) -> OverlayWindow:
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.setGeometry(0, 0, *size)
        overlay.set_selection(selection)
        return overlay

    def test_pin_hands_the_render_and_the_selections_absolute_rect_to_the_callback(self):
        overlay = self._overlay()
        seen = []
        overlay.delivery.on_pin_requested = lambda image, rect: seen.append((image, rect))

        overlay.delivery.pin_and_close()

        assert len(seen) == 1
        image, rect = seen[0]
        assert image.size() == overlay.delivery.rendered_image().size()
        # The frame's own logical origin is (0, 0) here, so the absolute
        # rect is the selection unchanged.
        assert rect == QRect(100, 100, 300, 250)

    def test_pin_closes_the_overlay(self):
        overlay = self._overlay()
        overlay.delivery.on_pin_requested = lambda image, rect: None

        overlay.delivery.pin_and_close()

        assert overlay.isHidden()

    def test_pin_never_opens_a_review_window(self):
        # Pin has no `tokens.AFTER_CAPTURE` outcome, so `outcome` is
        # whatever it already was -- possibly "review", left over from an
        # earlier choice. `delivery.on_captured` (the review window's own trigger)
        # must not fire at all for a pin, or a leftover "review" outcome
        # would open one alongside the pin.
        overlay = self._overlay()
        overlay.chooser.set_after("review")
        overlay.delivery.on_pin_requested = lambda image, rect: None
        captured = Mock()
        overlay.delivery.on_captured = captured

        overlay.delivery.pin_and_close()

        captured.assert_not_called()

    def test_pin_remembers_the_last_region(self, monkeypatch):
        remembered = []
        monkeypatch.setattr(
            setup_desktop, "save_last_region", lambda rect: remembered.append(rect)
        )
        overlay = self._overlay()
        overlay.delivery.on_pin_requested = lambda image, rect: None

        overlay.delivery.pin_and_close()

        assert remembered == [(100, 100, 300, 250)]

    def test_the_menus_pin_row_is_live_when_the_platform_can_pin(self, monkeypatch):
        monkeypatch.setattr(platform.current, "can_pin", lambda: True)
        overlay = self._overlay()

        overlay.destinations.open_menu()

        rows = {value: reason for value, _label, _note, _key, reason in overlay.destinations.menu._rows}
        assert rows["Pin"] == ""
        overlay.destinations.menu.close()

    def test_the_menus_pin_row_is_greyed_with_its_reason_when_the_platform_cannot(
        self, monkeypatch
    ):
        monkeypatch.setattr(platform.current, "can_pin", lambda: False)
        monkeypatch.setattr(
            platform.current, "pin_unavailable_reason", lambda: "no Wayland"
        )
        overlay = self._overlay()

        overlay.destinations.open_menu()

        rows = {value: reason for value, _label, _note, _key, reason in overlay.destinations.menu._rows}
        assert rows["Pin"] == "no Wayland"
        overlay.destinations.menu.close()

    def test_choosing_pin_from_the_menu_fires_it(self):
        overlay = self._overlay()
        seen = []
        overlay.delivery.on_pin_requested = lambda image, rect: seen.append(rect)

        overlay.destinations._choose("Pin")

        assert seen == [QRect(100, 100, 300, 250)]
        # Unlike Copy/Save/Open, Pin has no outcome to write back.
        assert overlay.outcome != "pin"


class TestASaveThatCannotBeWritten:
    """`output.save_image` raises `OSError` when Qt refuses the write -- a
    full disk, a folder made read-only. The overlay used to be handed a
    path to a file that was never written and toast "Saved to ...", and
    app added the missing file to the Recent list.
    """

    def _overlay(self, size=(120, 90)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, *size))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_it_says_what_went_wrong(self, monkeypatch):
        def refuse(_image, _directory=None):
            raise OSError("no space left on device")

        monkeypatch.setattr(output_module, "save_image", refuse)
        overlay = self._overlay()

        assert overlay.delivery.save() is None
        assert overlay.notices.toast.isVisible()
        assert "no space left on device" in overlay.notices.toast._text_label.text()

    def test_the_snip_is_still_reported_so_it_is_not_lost(self, monkeypatch):
        def refuse(_image, _directory=None):
            raise OSError("read-only file system")

        monkeypatch.setattr(output_module, "save_image", refuse)
        captured = []
        overlay = self._overlay()
        overlay.delivery.on_captured = lambda image, path: captured.append((image, path))

        overlay.delivery.save()

        # Reported with no path: the image is good even though the file is
        # not, so Open/Review still have something to work with rather than
        # the capture disappearing along with the failed write.
        assert len(captured) == 1
        assert captured[0][1] is None
        assert not captured[0][0].isNull()


class _HeldWrite:
    """An overlay with a selection, saving into a folder where the write waits
    to be released."""

    SELECTION = QRect(100, 100, 300, 250)

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    @pytest.fixture
    def writing(self, monkeypatch, tmp_path):
        folder = tmp_path / "snips"
        monkeypatch.setattr(setup_desktop, "load_save_folder", lambda *a, **k: folder)
        state = SimpleNamespace(folder=folder, go=threading.Event(), error=None)
        really_write = output_module.files.write_image

        def write_image(image, path):
            assert state.go.wait(10), "the test never let the write finish"
            if state.error is not None:
                raise state.error
            really_write(image, path)

        monkeypatch.setattr(output_module.files, "write_image", write_image)
        yield state
        state.go.set()
        _wait_until(lambda: not output_module.saves_in_flight())

    def _overlay(self, after="edit"):
        events = []
        frame = make_frame(image_size=(800, 600), logical_size=(800, 600))
        overlay = OverlayWindow(
            frame,
            on_dismissed=lambda: events.append("dismissed"),
            on_captured=lambda image, path, **facts: events.append(("captured", image, path, facts)),
        )
        overlay.setGeometry(0, 0, 800, 600)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.chooser.set_after(after)
        overlay.set_selection(self.SELECTION)
        return overlay, events

    def _finish(self, writing, events):
        writing.go.set()
        _wait_until(lambda: len(events) == 2)
        return events[1]

class TestASaveDoesNotHoldTheOverlayOpen(_HeldWrite):
    """Save, Open and an instant save close the overlay and write the file
    afterwards: encoding a 4K PNG takes 130-190 ms, and the frozen frame
    used to sit on screen for all of it after the user had let go.

    The write is held open here by a stand-in for `output.write_image`
    that waits to be released, so "while the file is being written" is a
    state the test stands in, not a race."""

    def test_the_overlay_closes_before_the_file_is_written(self, writing):
        overlay, events = self._overlay()

        overlay.bar.saveRequested.emit()

        assert not overlay.isVisible()
        assert events == ["dismissed"]
        assert list(writing.folder.iterdir()) == []

    def test_the_capture_is_reported_once_the_file_exists(self, writing):
        overlay, events = self._overlay()
        overlay.bar.saveRequested.emit()

        _kind, image, path, facts = self._finish(writing, events)

        assert path.parent == writing.folder and path.is_file()
        assert QImage(str(path)).size() == QSize(300, 250)
        assert image.size() == QSize(300, 250)
        assert facts == {"outcome": "edit", "save_error": None}
        assert [entry.name for entry in writing.folder.iterdir()] == [path.name]

    def test_open_hands_over_the_file_only_once_it_exists(self, writing):
        overlay, events = self._overlay()
        overlay.bar.openRequested.emit()
        assert events == ["dismissed"]

        _kind, _image, path, facts = self._finish(writing, events)

        assert path.is_file()
        assert facts["outcome"] == "review"

    def test_an_instant_save_closes_first_too(self, writing, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda *a, **k: True)
        overlay, events = self._overlay(after="instant")

        overlay.commit_selection(self.SELECTION)

        assert events == ["dismissed"]
        _kind, _image, path, facts = self._finish(writing, events)
        assert path.is_file()
        assert facts["outcome"] == "instant"

    def test_a_write_that_fails_copies_the_snip_and_says_why(self, writing, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        writing.error = OSError("no space left on device")
        overlay, events = self._overlay()
        overlay.bar.saveRequested.emit()
        assert copied == []

        _kind, image, path, facts = self._finish(writing, events)

        assert path is None
        assert facts == {"outcome": "edit", "save_error": "no space left on device"}
        assert [shot.size() for shot in copied] == [QSize(300, 250)]
        assert not image.isNull()
        assert list(writing.folder.iterdir()) == []

    def test_a_folder_that_cannot_be_made_is_reported_before_closing(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)

        def refuse(image, directory=None, *, on_written, pattern=None):
            raise PermissionError("access denied")

        monkeypatch.setattr(output_module, "save_image_later", refuse)
        overlay, events = self._overlay()

        overlay.bar.saveRequested.emit()

        [(_kind, _image, path, facts), dismissed] = events
        assert dismissed == "dismissed"
        assert path is None and facts["save_error"] == "access denied"
        assert len(copied) == 1

    def test_the_marks_on_screen_at_the_press_are_the_ones_saved(self, writing):
        # The picture is flattened at the press, on its own copy: nothing
        # done to the overlay while the file is written can reach it.
        overlay, events = self._overlay()
        overlay.ink.add(Redact(
            colour=QColor("#000000"), stroke_width=2,
            start=QPointF(150, 150), end=QPointF(250, 250),
        ))
        overlay.bar.saveRequested.emit()
        overlay.ink.clear()

        _kind, _image, path, _facts = self._finish(writing, events)

        assert QImage(str(path)).pixelColor(100, 100) == QColor(0, 0, 0)

    def test_saving_directly_still_writes_before_it_returns(self, writing):
        # `save()` itself is unchanged: a caller that wants the path back
        # gets a file that is already there.
        writing.go.set()
        overlay, events = self._overlay()

        path = overlay.delivery.save()

        assert path.is_file()
        assert overlay.isVisible()
        assert events[0][2] == path


class TestFinishingWithBoth(_HeldWrite):
    """"Both": every ending that saves copies as well."""

    @pytest.fixture(autouse=True)
    def both(self, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_copy_on_save", lambda *a, **k: True)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda *a, **k: True)
        self.copied = []
        monkeypatch.setattr(
            output_module,
            "copy_image_to_clipboard",
            lambda image, **kw: self.copied.append((image.size(), kw.get("saved_as"))),
        )

    def _assert_both(self, writing, events):
        # Copied before the file is there: the window has to still be up.
        assert [size for size, _path in self.copied] == [QSize(300, 250)]
        _kind, _image, path, facts = self._finish(writing, events)
        assert path.is_file()
        assert self.copied == [(QSize(300, 250), path)]
        assert facts["copied"] is True

    @pytest.mark.parametrize("after", ["edit", "save"])
    def test_the_bars_save(self, writing, after):
        overlay, events = self._overlay(after=after)

        overlay.bar.saveRequested.emit()

        self._assert_both(writing, events)

    def test_an_instant_snip(self, writing):
        overlay, events = self._overlay(after="instant")

        overlay.commit_selection(self.SELECTION)

        self._assert_both(writing, events)

    def test_enter(self, writing):
        overlay, events = self._overlay(after="save")

        QTest.keyClick(overlay, Qt.Key.Key_Return)

        self._assert_both(writing, events)

    @pytest.mark.parametrize("key, held, after", [
        # Asked for by name, so only that.
        (Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier, "save"),
        # Copy was picked for this snip.
        (Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, "edit"),
    ])
    def test_a_copy_alone_saves_nothing(self, writing, key, held, after):
        overlay, events = self._overlay(after=after)

        QTest.keyClick(overlay, key, held)

        assert not overlay.isVisible()
        assert [path for _size, path in self.copied] == [None]
        assert not writing.folder.exists()

    def test_opening_the_editor_copies_nothing(self, writing):
        overlay, events = self._overlay()

        overlay.bar.openRequested.emit()

        _kind, _image, path, facts = self._finish(writing, events)
        assert path.is_file()
        assert self.copied == [] and "copied" not in facts

    def test_a_write_that_fails_does_not_claim_both(self, writing):
        writing.error = OSError("no space left on device")
        overlay, events = self._overlay(after="save")
        overlay.bar.saveRequested.emit()

        _kind, _image, path, facts = self._finish(writing, events)

        assert path is None and "copied" not in facts


class TestAnInstantSnipShowsNoToolbar:
    """Reported: "if its gonna just instantly capture ... it should just
    show the capture region".

    `instant` finishes the snip on the release that ends the drag, so the
    annotation bar was appearing for the length of the drag and then
    vanishing -- offering a pen for a snip already on its way to the
    clipboard. The recording side was gated off the bar for the same
    complaint ("i shouldnt see the whole screenshooting tools") two reports
    ago; this is the stills half of it.
    """

    def _overlay(self, after, size=(160, 120)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.chooser.set_after(after)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_the_bar_stays_down_while_dragging(self):
        overlay = self._overlay("instant")

        overlay.set_selection(QRect(10, 10, 80, 60))

        assert not overlay.bar.isVisible()

    def test_the_selection_itself_is_still_there(self):
        overlay = self._overlay("instant")

        overlay.set_selection(QRect(10, 10, 80, 60))

        # The region is the whole point -- only the toolbar goes.
        assert overlay.selection.rect == QRect(10, 10, 80, 60)

    def test_a_destination_with_a_bar_still_shows_one(self):
        overlay = self._overlay("edit")

        overlay.set_selection(QRect(10, 10, 80, 60))

        assert overlay.bar.isVisible()
