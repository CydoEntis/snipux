import datetime
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QFile, QRectF, Qt
from PySide6.QtGui import QDesktopServices, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from app_support import (
    FakeCaptureBackend,
    FakeRecordingBackend,
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _record,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_capture_frame,
    make_controller,
    make_image,
    make_transport_state,
    qapp,
)
from snipux.app.recents import deleting
from snipux import history, output, platform, setup_desktop
from snipux.capture import BackendRegistry
from snipux.design import tokens
from snipux.history import Action, entries
from snipux.history.poster import Posters
from snipux.recording import RecorderRegistry


class TestSeveralJoined:
    @pytest.mark.parametrize("action", [Action.COPY, Action.EDIT])
    def test_what_they_made_goes_where_it_was_meant_to(
        self, make_controller, monkeypatch, action
    ):
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )
        copied, opened = [], []
        monkeypatch.setattr(output, "copy_image_to_clipboard", copied.append)
        monkeypatch.setattr(controller.editors, "open_picture", opened.append)
        picture = make_image()

        controller.history._on_joined(action, picture)

        assert (copied, opened) == (([], [picture]) if action is Action.EDIT else ([picture], []))


class TestTwoCompared:
    def _make(self, make_controller):
        return make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

    def test_edit_opens_it_unsaved_and_writes_nothing(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        picture = make_image()

        controller.history._on_compared(Action.EDIT, picture)

        (opened,) = controller.editors.window.pages
        assert opened.document_path is None and opened.has_unsaved_work
        assert list(tmp_path.rglob("*.png")) == []

    def test_copy_copies_it(self, make_controller, monkeypatch):
        controller = self._make(make_controller)
        copied = []
        monkeypatch.setattr(output, "copy_image_to_clipboard", copied.append)
        picture = make_image()

        controller.history._on_compared(Action.COPY, picture)

        assert copied == [picture] and controller.editors.window is None


class TestAppControllerCopyHistory:
    """The tray's Copy history: the last few copies, a click copying one
    again. The list itself is output's and tested in test_output.py."""

    @pytest.fixture(autouse=True)
    def _no_wl_copy(self, monkeypatch):
        monkeypatch.setattr(output.wlcopy.shutil, "which", lambda name: None)

    def _make(self, make_controller):
        return make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

    def _rows(self, controller):
        return [
            action for action in controller.copies_menu.qt.actions()
            if not action.isSeparator()
        ]

    def test_hidden_until_something_is_copied(self, make_controller):
        controller = self._make(make_controller)

        assert controller.copies_menu.qt.menuAction() not in controller.menu.qt.actions()

    def test_a_copy_anywhere_shows_up_without_the_menu_asking(self, make_controller):
        controller = self._make(make_controller)

        output.copy_text_to_clipboard("some recognised text")
        output.copy_image_to_clipboard(make_image())

        texts = [action.text() for action in self._rows(controller)]
        assert texts[0].startswith("Picture ")
        assert "some recognised text" in texts[1]
        assert texts[2] == "Clear history"
        assert controller.copies_menu.qt.menuAction() in controller.menu.qt.actions()

    def test_it_sits_below_recent_and_above_the_editors(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        output.copy_text_to_clipboard("copied")
        controller.captured.on_captured(make_image(), path)

        actions = controller.menu.qt.actions()
        recent = actions.index(controller.saves_menu.qt.menuAction())
        history = actions.index(controller.copies_menu.qt.menuAction())
        assert recent + 1 == history
        assert actions[history + 1] is controller.menu.editor_action

    def test_long_text_is_cut_short_in_its_row(self, make_controller):
        controller = self._make(make_controller)

        output.copy_text_to_clipboard("word " * 50)

        assert "…" in self._rows(controller)[0].text()

    def test_clicking_a_row_copies_it_again(self, make_controller, qapp):
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("the one I wanted")
        output.copy_text_to_clipboard("something later")

        self._rows(controller)[1].trigger()

        assert qapp.clipboard().text() == "the one I wanted"
        assert "the one I wanted" in self._rows(controller)[0].text()

    def test_clear_history_empties_and_hides_it(self, make_controller):
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("gone")

        self._rows(controller)[-1].trigger()

        assert output.copy_history() == []
        assert controller.copies_menu.qt.menuAction() not in controller.menu.qt.actions()


class TestAppControllerClothesline:
    """One click on the tray (or Show recents): recent copies and saves on a
    line, and what is asked of them. The line itself is tested in
    test_clothesline.py."""

    @pytest.fixture(autouse=True)
    def _no_wl_copy(self, monkeypatch):
        monkeypatch.setattr(output.wlcopy.shutil, "which", lambda name: None)

    @pytest.fixture
    def controller(self, make_controller):
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )
        yield controller
        controller.history.close()

    @pytest.fixture
    def said(self, controller, monkeypatch):
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
        monkeypatch.setattr(controller.notices, "warn", said.append)
        return said

    def _saved(self, tmp_path, name="snip.png"):
        path = tmp_path / name
        image = QImage(40, 30, QImage.Format.Format_RGB32)
        image.fill(0xFF00FF00)
        image.save(str(path), "PNG")
        return path

    def _open(self, controller):
        controller.open_history()
        return controller.history.overlay

    def _hung(self, overlay):
        return [card.entry for card in overlay.rail.cards]

    def test_show_history_opens_one_line_with_both(self, controller, tmp_path):
        path = self._saved(tmp_path)
        controller.captured.on_captured(make_image(), path)
        output.copy_text_to_clipboard("copied text")

        controller.menu.history_action.trigger()
        first = controller.history.overlay
        controller.menu.history_action.trigger()

        assert controller.history.overlay is first
        assert set(self._hung(first)) == {path, output.copy_history()[0]}

    def test_it_covers_the_screen_the_platform_says_is_in_use(self, controller, monkeypatch, qapp):
        screen = qapp.primaryScreen()
        monkeypatch.setattr(
            platform.current, "active_screen_geometry", lambda: screen.geometry()
        )

        assert self._open(controller).geometry() == screen.geometry()

    def test_a_snip_takes_it_down(self, controller, monkeypatch):
        overlay = self._open(controller)
        monkeypatch.setattr(controller.snips, "start", lambda **_: None)

        controller.start_capture()

        assert not overlay.isVisible()

    def test_a_copy_while_it_is_open_shows_up_on_it(self, controller):
        overlay = self._open(controller)

        output.copy_text_to_clipboard("arrived later")

        assert [entry.value for entry in self._hung(overlay)] == ["arrived later"]

    def test_copying_a_saved_image_copies_its_picture(self, controller, qapp, tmp_path):
        path = self._saved(tmp_path)
        overlay = self._open(controller)

        overlay.acted.emit(Action.COPY, path)

        assert qapp.clipboard().image().pixel(0, 0) == 0xFF00FF00
        assert overlay.isVisible() and overlay.toast.text == "Copied again"
        # The file and the copy of it are one capture.
        assert len(overlay.rail.cards) == 1

    def test_copying_a_saved_recording_copies_the_file(self, controller, monkeypatch, tmp_path):
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"x")
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)

        self._open(controller).acted.emit(Action.COPY, path)

        assert copied == [path]

    def test_a_real_click_survives_the_line_being_rebuilt_under_it(
        self, controller, qapp, monkeypatch
    ):
        # The copy rebuilds the line while the clicked button's card is still
        # in its own handler; PySide6 reports an exception there through here.
        raised = []
        monkeypatch.setattr(sys, "excepthook", lambda *exc: raised.append(exc))
        output.copy_text_to_clipboard("wanted")
        output.copy_text_to_clipboard("later")
        card = self._open(controller).rail.cards[1]

        button = card.buttons[Action.COPY]
        card.pill.show()
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        qapp.processEvents()

        assert qapp.clipboard().text() == "wanted"
        assert raised == []

    def test_a_recording_that_is_gone_says_so_and_comes_off(
        self, controller, said, tmp_path, monkeypatch
    ):
        # Reading its poster would hold the file open, and Windows will not
        # delete a file that is open.
        monkeypatch.setattr(Posters, "make", lambda self, paths: None)
        output.copy_text_to_clipboard("still here")
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"x")
        output.copy_file_to_clipboard(path)
        overlay = self._open(controller)
        assert len(overlay.rail.cards) == 2

        path.unlink()
        overlay.acted.emit(Action.COPY, output.copy_history()[0])
        controller.copies.recopy(output.copy_history()[0])

        assert len(overlay.rail.cards) == 1
        assert len(said) == 2 and all("clip.mp4 is gone" in message for message in said)

    def test_editing_opens_a_file_or_a_picture_that_has_none(
        self, controller, monkeypatch, tmp_path
    ):
        path = self._saved(tmp_path)
        output.copy_image_to_clipboard(make_image())
        opened = []
        monkeypatch.setattr(controller.editors, "open_path", opened.append)

        self._open(controller).acted.emit(Action.EDIT, path)
        self._open(controller).acted.emit(Action.EDIT, output.copy_history()[0])

        assert opened == [path]
        (page,) = controller.editors.reviews
        assert page.document_path is None
        controller.editors.window.close()

    def test_floating_keeps_it_on_the_screen(self, controller, tmp_path):
        self._open(controller).acted.emit(Action.FLOAT, self._saved(tmp_path))

        (pin,) = controller.pins.windows
        pin.close()

    def test_saving_a_copy_hangs_the_file_too(self, controller, said, tmp_path):
        setup_desktop.save_save_folder(tmp_path)
        output.copy_image_to_clipboard(make_image())
        overlay = self._open(controller)

        overlay.acted.emit(Action.SAVE, output.copy_history()[0])
        while output.saves_in_flight():
            QApplication.processEvents()

        assert controller.saves.existing()[0] in self._hung(overlay)
        assert overlay.isVisible() and overlay.toast.text.startswith("Saved to")
        assert len(overlay.rail.cards) == 1

    @pytest.fixture
    def trashed(self, monkeypatch):
        trashed = []
        monkeypatch.setattr(
            QFile, "moveToTrash", lambda name: (trashed.append(name) or True, "")
        )
        return trashed

    def _time_is_up(self, qapp, monkeypatch):
        QTest.qWait(80)
        qapp.processEvents()

    @pytest.fixture
    def short_undo(self, monkeypatch):
        monkeypatch.setattr(deleting, "UNDO_MS", 20)

    def test_deleting_a_copy_takes_it_off_and_then_forgets_it(
        self, controller, qapp, monkeypatch, short_undo
    ):
        output.copy_text_to_clipboard("kept")
        output.copy_text_to_clipboard("gone")
        overlay = self._open(controller)

        overlay.acted.emit(Action.DELETE, output.copy_history()[0])

        assert len(overlay.rail.cards) == 1 and overlay.isVisible()
        assert overlay.toast.text == "Deleted"
        assert len(output.copy_history()) == 2
        self._time_is_up(qapp, monkeypatch)
        assert [item.value for item in output.copy_history()] == ["kept"]

    def test_a_deleted_file_is_not_touched_while_it_can_be_had_back(
        self, controller, trashed, tmp_path
    ):
        path = self._saved(tmp_path)
        controller.saves.add(path)
        overlay = self._open(controller)

        overlay.acted.emit(Action.DELETE, path)
        assert overlay.rail.cards == []
        overlay.close()

        assert trashed == [] and path.exists()
        assert controller.saves.existing() == [path]

    def test_undo_brings_it_back_and_nothing_is_ever_trashed(
        self, controller, qapp, monkeypatch, short_undo, trashed, tmp_path
    ):
        path = self._saved(tmp_path)
        controller.saves.add(path)
        overlay = self._open(controller)

        overlay.acted.emit(Action.DELETE, path)
        overlay.toast.undo_button.click()
        self._time_is_up(qapp, monkeypatch)

        assert trashed == [] and self._hung(overlay) == [path]
        assert overlay.toast.text == "Restored" and overlay.rail.selected == path

    def test_deleting_a_saved_file_puts_it_in_the_trash(
        self, controller, qapp, monkeypatch, short_undo, trashed, tmp_path
    ):
        path = self._saved(tmp_path)
        controller.saves.add(path)
        overlay = self._open(controller)

        overlay.acted.emit(Action.DELETE, path)
        # Closing does not cut the time short, or drop what was asked.
        overlay.close()
        self._time_is_up(qapp, monkeypatch)

        assert trashed == [str(path)]
        assert controller.saves.existing() == []

    def test_the_copy_of_a_deleted_file_goes_with_it(
        self, controller, qapp, monkeypatch, short_undo, trashed, tmp_path
    ):
        path = self._saved(tmp_path)
        controller.saves.add(path)
        output.copy_image_to_clipboard(make_image(), saved_as=path)
        overlay = self._open(controller)

        overlay.acted.emit(Action.DELETE, path)
        assert overlay.rail.cards == []
        self._time_is_up(qapp, monkeypatch)

        assert overlay.rail.cards == [] and output.copy_history() == []

    def test_a_file_the_trash_will_not_have_is_left_where_it_is(
        self, controller, said, qapp, monkeypatch, short_undo, tmp_path
    ):
        path = self._saved(tmp_path)
        controller.saves.add(path)
        monkeypatch.setattr(QFile, "moveToTrash", lambda name: (False, ""))
        overlay = self._open(controller)

        overlay.acted.emit(Action.DELETE, path)
        self._time_is_up(qapp, monkeypatch)

        assert path.exists() and self._hung(overlay) == [path]
        assert said == ["Could not move snip.png to the trash."]

    def test_pinning_a_copy_keeps_it_there_once(self, controller):
        output.copy_text_to_clipboard("kept")
        overlay = self._open(controller)

        overlay.acted.emit(Action.PIN, output.copy_history()[0])

        (entry,) = self._hung(overlay)
        assert entry.value == "kept" and entry.pin_id
        assert overlay.toast.text.startswith("Pinned")
        overlay.acted.emit(Action.COPY, entry)
        assert self._hung(overlay) == [entry]
        overlay.acted.emit(Action.PIN, entry)
        assert overlay.toast.text == "Unpinned"
        (back,) = self._hung(overlay)
        assert back.value == "kept" and not back.pin_id

    def test_saving_a_pinned_picture_keeps_the_file_pinned(self, controller, tmp_path):
        setup_desktop.save_save_folder(tmp_path)
        output.copy_image_to_clipboard(make_image())
        overlay = self._open(controller)
        overlay.acted.emit(Action.PIN, output.copy_history()[0])

        overlay.acted.emit(Action.SAVE, self._hung(overlay)[0])
        while output.saves_in_flight():
            QApplication.processEvents()

        (path,) = controller.saves.existing()
        assert self._hung(overlay) == [path]
        assert controller.history.overlay.browsing.catalog.is_pinned(path)

    def test_show_in_folder_opens_the_folder(self, controller, monkeypatch, tmp_path):
        opened = []
        monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url))

        self._open(controller).acted.emit(Action.FOLDER, self._saved(tmp_path))

        assert [Path(url.toLocalFile()) for url in opened] == [tmp_path]


class TestAppControllerRecentCaptures:
    """#85: a tray Recent section listing the last few captures, newest
    first, each row opening the file it names.
    """

    def _make(self, make_controller):
        return make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

    def _recent_texts(self, controller):
        return [action.text() for action in controller.saves_menu.qt.actions()]

    def _start_a_recording(self, make_controller, monkeypatch, after="save"):
        # Duplicated from TestAppControllerLandingRecording's own helper,
        # the same way that class's helper is itself already duplicated
        # from TestAppControllerRecordingHud's -- each class here keeps its
        # own copy rather than sharing one across files.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", after)
        return controller, backend

    def test_nothing_appears_in_the_tray_menu_with_an_empty_list(self, make_controller):
        controller = self._make(make_controller)

        assert controller.saves_menu.qt.menuAction() not in controller.menu.qt.actions()
        assert self._recent_texts(controller) == []

    def test_a_still_with_a_file_is_added_newest_first(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        first = tmp_path / "Screenshot from 2026-09-16 10-00-00.png"
        first.write_bytes(b"one")
        second = tmp_path / "Screenshot from 2026-09-16 10-05-00.png"
        second.write_bytes(b"two")

        controller.captured.on_captured(make_image(), first)
        controller.captured.on_captured(make_image(), second)

        assert self._recent_texts(controller) == [second.name, first.name]
        assert controller.saves_menu.qt.menuAction() in controller.menu.qt.actions()

    def test_starting_up_lists_recent_saves_without_decoding_them(
        self, make_controller, tmp_path, monkeypatch
    ):
        # Every recent save was decoded full-size before the tray icon was
        # even shown.
        saved = tmp_path / "Screenshot from 2026-09-16 10-00-00.png"
        make_image().save(str(saved), "PNG")
        setup_desktop.save_recent_captures([saved])
        decoded = []
        monkeypatch.setattr(
            history, "saved_thumbnail", lambda path: decoded.append(path)
        )

        controller = self._make(make_controller)

        assert self._recent_texts(controller) == [saved.name]
        assert decoded == []

    def test_opening_the_menu_gives_the_rows_their_pictures(
        self, make_controller, tmp_path
    ):
        saved = tmp_path / "Screenshot from 2026-09-16 10-00-00.png"
        make_image().save(str(saved), "PNG")
        setup_desktop.save_recent_captures([saved])
        controller = self._make(make_controller)

        controller.menu.qt.aboutToShow.emit()

        assert not controller.saves_menu.qt.actions()[0].icon().isNull()

    def test_a_snip_just_saved_is_not_decoded_again_for_its_row(
        self, make_controller, tmp_path, monkeypatch
    ):
        controller = self._make(make_controller)
        saved = tmp_path / "Screenshot from 2026-09-16 10-00-00.png"
        image = make_image()
        image.save(str(saved), "PNG")

        def never(*_args):
            raise AssertionError("the saved file was read back")

        monkeypatch.setattr(history.thumbnails, "QImageReader", never)
        controller.captured.on_captured(image, saved)

        assert not controller.saves_menu.qt.actions()[0].icon().isNull()

    def test_a_clipboard_only_still_adds_nothing(self, make_controller):
        controller = self._make(make_controller)

        controller.captured.on_captured(make_image(), None)

        assert self._recent_texts(controller) == []
        assert controller.saves_menu.qt.menuAction() not in controller.menu.qt.actions()

    def test_a_row_names_the_filename_not_the_full_path(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        nested = tmp_path / "deeply" / "nested" / "folder"
        nested.mkdir(parents=True)
        path = nested / "snip.png"
        path.write_bytes(b"x")

        controller.captured.on_captured(make_image(), path)

        assert self._recent_texts(controller) == ["snip.png"]

    def test_the_menu_lists_only_the_newest(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        paths = []
        for index in range(tokens.TRAY_SAVES + 2):
            path = tmp_path / f"snip-{index}.png"
            path.write_bytes(b"x")
            paths.append(path)
            controller.captured.on_captured(make_image(), path)

        newest_first = list(reversed(paths[-tokens.TRAY_SAVES :]))
        assert self._recent_texts(controller) == [p.name for p in newest_first]

    def test_clicking_a_row_opens_it_with_the_system_default_app(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller = self._make(make_controller)
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        controller.captured.on_captured(make_image(), path)
        opened = []
        monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url))

        controller.saves_menu.qt.actions()[0].trigger()

        assert len(opened) == 1
        # As paths, not strings: Qt spells a Windows path with forward
        # slashes, and `str(path)` with backslashes.
        assert Path(opened[0].toLocalFile()) == path

    def test_a_row_whose_file_is_missing_is_dropped_when_the_menu_rebuilds(
        self, make_controller, tmp_path
    ):
        controller = self._make(make_controller)
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        controller.captured.on_captured(make_image(), path)
        path.unlink()

        # aboutToShow, not another capture landing -- see the ticket's own
        # Context note on why the rebuild can't rely on this signal alone,
        # covered separately by the "capture lands" tests above.
        controller.menu.qt.aboutToShow.emit()

        assert self._recent_texts(controller) == []
        assert controller.saves_menu.qt.menuAction() not in controller.menu.qt.actions()
        assert setup_desktop.load_recent_captures() == []

    def test_clicking_a_row_whose_file_vanished_since_the_last_rebuild_removes_it_with_a_toast(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller = self._make(make_controller)
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        controller.captured.on_captured(make_image(), path)
        action = controller.saves_menu.qt.actions()[0]
        path.unlink()  # vanished after the rebuild, before the click
        opened = []
        monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url))
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))

        action.trigger()

        assert opened == []
        assert len(said) == 1
        assert path.name in said[0]
        assert setup_desktop.load_recent_captures() == []
        assert self._recent_texts(controller) == []

    def test_a_recording_saved_to_a_folder_is_added(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._start_a_recording(make_controller, monkeypatch, after="save")

        controller.recording.stop()

        # The actual recording, not config.json's own directory (the Recent
        # list this test is exercising lives there too).
        landed = next(p for p in tmp_path.iterdir() if p.is_file())
        assert self._recent_texts(controller) == [landed.name]

    def test_a_recording_opened_in_the_player_is_added(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._start_a_recording(make_controller, monkeypatch, after="open")
        # Never the real player: it would load the fake recording's bytes into
        # a media backend, which on Windows takes the test process down.
        opened = []
        monkeypatch.setattr(controller.editors, "open_player", opened.append)

        controller.recording.stop()

        landed = next(p for p in tmp_path.iterdir() if p.is_file())
        assert opened == [landed]
        assert self._recent_texts(controller) == [landed.name]

    def test_a_recording_copied_to_the_clipboard_adds_nothing(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._start_a_recording(
            make_controller, monkeypatch, after="instant"
        )
        monkeypatch.setattr(output, "copy_file_to_clipboard", lambda path: None, lambda editor: None)

        controller.recording.stop()

        assert self._recent_texts(controller) == []
        assert list(tmp_path.iterdir()) == []

    def test_the_list_survives_a_restart(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        controller.captured.on_captured(make_image(), path)

        fresh = self._make(make_controller)

        assert self._recent_texts(fresh) == [path.name]


def test_a_snip_both_copied_and_saved_is_listed_once(tmp_path):
    saved = tmp_path / "snip.png"
    saved.write_bytes(b"")
    both = output.CopiedItem("image", QImage(), datetime.datetime.now(), saved_as=saved)
    only_copied = output.CopiedItem("text", "words", datetime.datetime.now())

    listed = entries.newest_first([both, only_copied], [saved])

    assert both not in listed
    assert saved in listed and only_copied in listed
