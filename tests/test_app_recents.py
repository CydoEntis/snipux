import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, QRectF, Qt
from PyQt6.QtGui import QDesktopServices, QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QSystemTrayIcon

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
from snipux import history, output, setup_desktop
from snipux.capture import BackendRegistry
from snipux.recording import RecorderRegistry


class TestAppControllerCopyHistory:
    """The tray's Copy history: the last few copies, a click copying one
    again. The list itself is output.py's and tested in test_output.py."""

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


class TestAppControllerHistoryPanel:
    """Double-click (or Show history): the panel of recent copies and
    saves. The panel itself is tested in test_history.py."""

    @pytest.fixture(autouse=True)
    def _no_wl_copy(self, monkeypatch):
        monkeypatch.setattr(output.wlcopy.shutil, "which", lambda name: None)

    def _make(self, make_controller):
        return make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

    def _saved(self, tmp_path, name="snip.png"):
        path = tmp_path / name
        image = QImage(40, 30, QImage.Format.Format_RGB32)
        image.fill(0xFF00FF00)
        image.save(str(path), "PNG")
        return path

    def test_show_history_opens_one_panel_with_both_lists(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("copied text")
        controller.captured.on_captured(make_image(), self._saved(tmp_path))

        controller.menu.history_action.trigger()
        first = controller.history.panel
        controller.menu.history_action.trigger()

        assert controller.history.panel is first
        assert len(first.cards) == 1
        first.show_tab("Saved")
        assert len(first.cards) == 1
        first.close()

    def test_a_copy_while_it_is_open_shows_up_in_it(self, make_controller):
        controller = self._make(make_controller)
        controller.open_history()

        output.copy_text_to_clipboard("arrived later")

        assert controller.history.panel.cards[0].preview.text() == "arrived later"
        controller.history.panel.close()

    def test_clicking_a_saved_image_copies_its_picture(self, make_controller, qapp, tmp_path):
        controller = self._make(make_controller)
        path = self._saved(tmp_path)
        controller.open_history()

        controller.history.panel.copy_requested.emit(path)

        assert qapp.clipboard().image().pixel(0, 0) == 0xFF00FF00
        assert controller.history.panel is None or not controller.history.panel.isVisible()

    def test_clicking_a_saved_recording_copies_the_file(self, make_controller, monkeypatch, tmp_path):
        controller = self._make(make_controller)
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"x")
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)
        controller.open_history()

        controller.history.panel.copy_requested.emit(path)

        assert copied == [path]

    def test_clicking_a_copy_puts_it_back(self, make_controller, qapp):
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("wanted")
        output.copy_text_to_clipboard("later")
        controller.open_history()

        controller.history.panel.copy_requested.emit(output.copy_history()[1])

        assert qapp.clipboard().text() == "wanted"

    def test_a_real_click_survives_the_list_being_rebuilt_under_it(
        self, make_controller, qapp, monkeypatch
    ):
        # The copy rebuilds the panel while the clicked card is still in its
        # own mouse handler; PyQt reports an exception there through here.
        raised = []
        monkeypatch.setattr(sys, "excepthook", lambda *exc: raised.append(exc))
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("wanted")
        output.copy_text_to_clipboard("later")
        controller.open_history()
        card = controller.history.panel.cards[1]

        QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
        qapp.processEvents()

        assert qapp.clipboard().text() == "wanted"
        assert raised == []

    def test_a_copied_recording_that_is_gone_is_not_listed(
        self, make_controller, tmp_path
    ):
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("still here")
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"x")
        output.copy_file_to_clipboard(path)
        controller.open_history()
        assert len(controller.history.panel.cards) == 2

        path.unlink()
        controller.history.panel.copy_requested.emit(output.copy_history()[0])

        assert len(controller.history.panel.cards) == 1

    def test_a_copied_recording_that_is_gone_says_so(self, make_controller, monkeypatch, tmp_path):
        controller = self._make(make_controller)
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"x")
        output.copy_file_to_clipboard(path)
        path.unlink()
        said, recopied = [], []
        monkeypatch.setattr(controller.notices, "say", said.append)
        monkeypatch.setattr(output, "recopy", recopied.append)
        controller.open_history()

        controller.history.panel.copy_requested.emit(output.copy_history()[0])
        controller.copies_menu.qt.actions()[0].trigger()
        controller.history.panel.close()

        assert recopied == []
        assert len(said) == 2 and all("clip.mp4 is gone" in message for message in said)

    def test_open_goes_to_the_default_app(self, make_controller, monkeypatch, tmp_path):
        controller = self._make(make_controller)
        path = self._saved(tmp_path)
        opened = []
        monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url))
        controller.open_history()

        controller.history.panel.open_requested.emit(path)

        assert [Path(url.toLocalFile()) for url in opened] == [path]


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

    def test_capped_at_the_max(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        paths = []
        for index in range(setup_desktop.RECENT_CAPTURES_MAX + 2):
            path = tmp_path / f"snip-{index}.png"
            path.write_bytes(b"x")
            paths.append(path)
            controller.captured.on_captured(make_image(), path)

        newest_first = list(reversed(paths[-setup_desktop.RECENT_CAPTURES_MAX :]))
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
        monkeypatch.setattr(controller.notices, "say", said.append)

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
