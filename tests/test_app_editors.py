import weakref
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QMimeData, QRect, QRectF, QUrl
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QSystemTrayIcon

from app_support import (
    FILL_COLOR,
    FakeCaptureBackend,
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_capture_frame,
    make_controller,
    make_image,
    make_transport_state,
    qapp,
)
from snipux import setup_desktop
from snipux.overlay import delivery as overlay_module
from snipux.capture import BackendRegistry


class TestReviewWindowIntegration:
    """The review window is off unless Settings turns it on, and opens only
    for a real capture -- never for a cancelled snip.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def test_no_window_opens_when_the_setting_is_off(self, make_controller, monkeypatch):
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "clip")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.delivery.copy()

        assert controller.editors.reviews == []

    def test_a_window_opens_when_the_setting_is_on(self, make_controller, monkeypatch):
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.delivery.copy()

        assert len(controller.editors.reviews) == 1

    def test_cancelling_a_snip_opens_nothing(self, make_controller, monkeypatch):
        # Esc is not a capture. _on_captured fires from copy()/save() only,
        # never from the dismissal hook that every ending routes through.
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.close()

        assert controller.editors.reviews == []

    def test_the_setting_is_read_fresh_for_each_snip(self, make_controller, monkeypatch):
        # Toggling it in Settings should take effect on the next snip, not
        # the next launch.
        enabled = [False]
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture",
                            lambda cd=None: "review" if enabled[0] else "clip")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))
        controller.overlay.window.delivery.copy()
        assert controller.editors.reviews == []

        enabled[0] = True
        # A whole new snip, not another copy off the stale overlay: the
        # chooser reads the setting when it opens, so that is the moment
        # the toggle has to be picked up. The first session has to end
        # first or start_capture just surfaces the overlay already open.
        controller.overlay.window.close()
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))
        controller.overlay.window.delivery.copy()

        assert len(controller.editors.reviews) == 1

    def test_several_snips_leave_several_windows_open(self, make_controller, monkeypatch):
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.delivery.copy()
        controller.overlay.window.delivery.copy()

        assert len(controller.editors.reviews) == 2

    def test_a_closed_window_is_forgotten(self, make_controller, monkeypatch):
        # Otherwise a long session accumulates every snip it ever took.
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))
        controller.overlay.window.delivery.copy()

        controller.editors.reviews[0].close()

        assert controller.editors.reviews == []


class TestClosedWindowsAreReleased:
    """A closed pin, review window or player goes at once, with the
    full-size picture it holds. Each used to be kept alive by its own
    `closed` connection -- a lambda holding the window, held by the window
    -- until Python's cycle collector happened to run, if it could see the
    cycle at all. Nothing here calls `gc.collect()`.
    """

    @staticmethod
    def _controller(make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )

    @staticmethod
    def _close_and_let_the_loop_turn(windows):
        """Closes the one window in `windows` and returns a weak reference
        to it, with no strong one left behind in the test."""
        gone = weakref.ref(windows[0])
        windows[0].close()
        # The controller answers with a fresh list of what is open in the
        # editor, so this one would go on holding it.
        windows.clear()
        # Twice: a page of the editor window is let go of on one turn and
        # collected on the next.
        QCoreApplication.processEvents()
        QCoreApplication.processEvents()
        return gone

    def test_a_closed_pin_is_gone(self, make_controller):
        controller = self._controller(make_controller)
        controller.pins.show(make_image(), QRect(10, 10, 100, 80))

        gone = self._close_and_let_the_loop_turn(controller.pins.windows)

        assert controller.pins.windows == []
        assert gone() is None

    def test_a_closed_screenshot_is_gone(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        target = tmp_path / "shot.png"
        QImage(16, 9, QImage.Format.Format_RGB32).save(str(target), "PNG")
        controller.open_path(target)

        gone = self._close_and_let_the_loop_turn(controller.editors.reviews)

        assert controller.editors.reviews == []
        # The window is still open, so it must not be what is holding it.
        assert controller.editors.window is not None
        assert gone() is None

    def test_a_closed_recording_is_gone(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        target = tmp_path / "clip.mp4"
        target.write_bytes(b"")
        controller.open_path(target)

        gone = self._close_and_let_the_loop_turn(controller.editors.players)

        assert controller.editors.players == []
        assert gone() is None

    def test_a_closed_editor_window_takes_what_was_open_in_it(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        target = tmp_path / "shot.png"
        QImage(16, 9, QImage.Format.Format_RGB32).save(str(target), "PNG")
        controller.open_path(target)
        page = weakref.ref(controller.editors.reviews[0])
        window = weakref.ref(controller.editors.window)

        controller.editors.window.close()
        QCoreApplication.processEvents()
        QCoreApplication.processEvents()

        assert controller.editors.window is None
        assert (page(), window()) == (None, None)


class TestOpenImagePath:
    """`AppController.open_image_path` -- what `snipux PATH` and a
    socket-forwarded PATH both end up calling once this instance is (or
    becomes) the resident one. `TestOpenPathArgument` covers the CLI shape
    that reaches it.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )

    @staticmethod
    def _write_png(path: Path, width: int, height: int) -> None:
        image = QImage(width, height, QImage.Format.Format_RGB32)
        image.fill(FILL_COLOR)
        assert image.save(str(path), "PNG")

    def test_opens_a_review_window_at_the_images_own_dimensions(
        self, make_controller, tmp_path
    ):
        controller = self._controller(make_controller)
        target = tmp_path / "photo.png"
        self._write_png(target, 300, 150)

        controller.editors.open_image(target)

        assert len(controller.editors.reviews) == 1
        assert controller.editors.reviews[0].title_detail.text() == "300 × 150"

    def test_titles_the_window_with_the_filename(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        target = tmp_path / "photo from a friend.png"
        self._write_png(target, 20, 20)

        controller.editors.open_image(target)

        assert controller.editors.reviews[0].title_label.text() == "photo from a friend.png"

    def test_several_paths_leave_several_windows_open(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        first = tmp_path / "first.png"
        second = tmp_path / "second.png"
        self._write_png(first, 10, 10)
        self._write_png(second, 10, 10)

        controller.editors.open_image(first)
        controller.editors.open_image(second)

        assert len(controller.editors.reviews) == 2

    def test_a_non_image_file_is_rejected_with_its_message_and_opens_nothing(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Same "force the tray branch" reasoning as the failed-capture test
        # above this one's own equivalent for --snip: the no-tray fallback
        # for this same failure path is covered separately below.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = self._controller(make_controller)
        target = tmp_path / "notes.txt"
        target.write_text("this is not an image")

        controller.editors.open_image(target)

        assert controller.editors.reviews == []
        assert len(calls) == 1
        assert "notes.txt" in calls[0]

    def test_a_missing_file_is_rejected_with_its_message_and_opens_nothing(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = self._controller(make_controller)
        target = tmp_path / "does-not-exist.png"

        controller.editors.open_image(target)

        assert controller.editors.reviews == []
        assert len(calls) == 1
        assert "does-not-exist.png" in calls[0]

    def test_a_rejected_file_is_reported_on_stdout_with_no_tray(
        self, make_controller, monkeypatch, tmp_path, capsys
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        controller = self._controller(make_controller)
        target = tmp_path / "does-not-exist.png"

        controller.editors.open_image(target)

        assert controller.editors.reviews == []
        assert "does-not-exist.png" in capsys.readouterr().out


class TestOpenPathRoutesByType:
    """`AppController.open_path` -- what `snipux PATH` reaches in the
    resident, whether this process became it or the path was forwarded.
    A recording goes to the player and anything else to the review window.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )

    @pytest.mark.parametrize("name", ["clip.mp4", "clip.webm", "clip.MKV", "clip.mov"])
    def test_a_recording_opens_in_the_player(self, make_controller, monkeypatch, tmp_path, name):
        controller = self._controller(make_controller)
        opened = []
        monkeypatch.setattr(controller.editors, "open_player", opened.append)
        target = tmp_path / name
        target.write_bytes(b"")

        controller.open_path(target)

        assert opened == [target]
        assert controller.editors.reviews == []

    def test_an_image_opens_in_the_review_window(self, make_controller, monkeypatch, tmp_path):
        controller = self._controller(make_controller)
        monkeypatch.setattr(
            controller.editors, "open_player", lambda path: pytest.fail("not a recording")
        )
        target = tmp_path / "shot.png"
        QImage(12, 10, QImage.Format.Format_RGB32).save(str(target), "PNG")

        controller.open_path(target)

        assert [review.title_label.text() for review in controller.editors.reviews] == ["shot.png"]

    def test_a_forwarded_recording_opens_in_the_player(self, make_controller, monkeypatch, tmp_path):
        state = make_transport_state()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(state),
        )
        opened = []
        monkeypatch.setattr(controller.editors, "open_player", opened.append)
        target = tmp_path / "clip.webm"
        target.write_bytes(b"")
        state["claimed"] = True

        FakeTransport(state).send_open_request(target)

        assert opened == [target]

    def test_a_missing_file_is_reported_and_opens_nothing(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = self._controller(make_controller)
        monkeypatch.setattr(
            controller.editors, "open_player", lambda path: pytest.fail("nothing to play")
        )

        controller.open_path(tmp_path / "gone.mp4")

        assert controller.editors.reviews == []
        assert len(calls) == 1
        assert "gone.mp4" in calls[0]


class _FakeFileDrop:
    """What an editor's `dropEvent` reads off a real drop of one file."""

    def __init__(self, path: Path):
        self._mime = QMimeData()
        self._mime.setUrls([QUrl.fromLocalFile(str(path))])

    def mimeData(self):
        return self._mime

    def acceptProposedAction(self) -> None:
        pass


class TestOpenEditor:
    """A forwarded `--editor`, or either flag it replaced, opens the editor
    window in the resident, and everything opened afterwards joins it."""

    @staticmethod
    def _controller(make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )

    @pytest.mark.parametrize("editor", ["image", "video"])
    def test_a_forwarded_request_opens_the_editor(self, make_controller, editor):
        state = make_transport_state()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(state),
        )
        state["claimed"] = True

        FakeTransport(state).send_editor_request(editor)

        assert controller.editors.window.isVisible()

    def test_a_screenshot_and_a_recording_share_one_window(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        shot = tmp_path / "shot.png"
        QImage(16, 9, QImage.Format.Format_RGB32).save(str(shot), "PNG")
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"")

        controller.open_path(shot)
        window = controller.editors.window
        controller.open_path(clip)

        assert controller.editors.window is window
        assert [page.document_path for page in window.pages] == [shot, clip]
        assert window.current_page is controller.editors.players[0]

    def test_a_file_already_open_is_shown_rather_than_opened_twice(
        self, make_controller, tmp_path
    ):
        controller = self._controller(make_controller)
        paths = [tmp_path / "one.png", tmp_path / "two.png"]
        for path in paths:
            QImage(16, 9, QImage.Format.Format_RGB32).save(str(path), "PNG")
            controller.open_path(path)

        controller.open_path(paths[0])

        assert len(controller.editors.reviews) == 2
        assert controller.editors.window.current_page is controller.editors.reviews[0]

    def test_a_dropped_file_opens_beside_what_is_open(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        controller.open_editor()
        shot = tmp_path / "shot.png"
        QImage(12, 8, QImage.Format.Format_RGB32).save(str(shot), "PNG")
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"")

        controller.editors.window.dropEvent(_FakeFileDrop(shot))
        controller.editors.window.dropEvent(_FakeFileDrop(clip))

        assert [review.title_label.text() for review in controller.editors.reviews] == ["shot.png"]
        assert [player.path for player in controller.editors.players] == [clip]

    def test_closing_it_lets_it_go(self, make_controller):
        controller = self._controller(make_controller)
        controller.open_editor()

        controller.editors.window.close()

        assert controller.editors.window is None

    def test_a_clip_exported_from_it_joins_recent(
        self, make_controller, monkeypatch, tmp_path
    ):
        # The only trace of a trimmed clip was a status line that faded.
        controller = self._controller(make_controller)
        added = []
        monkeypatch.setattr(setup_desktop, "add_recent_capture", added.append)
        rebuilt = []
        controller.saves_menu.rebuilt.connect(lambda: rebuilt.append(True))
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"")
        controller.open_path(clip)
        trimmed = tmp_path / "clip (trimmed).mp4"

        controller.editors.players[0].exported.emit(str(trimmed))

        assert added == [trimmed]
        assert rebuilt == [True]

    def test_a_save_shows_up_in_the_open_editor(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        controller.open_editor()
        path = tmp_path / "snip.png"
        make_image().save(str(path), "PNG")

        controller.captured.on_captured(make_image(), path, outcome="edit")

        assert list(controller.editors.window.sidebar.recent_tiles) == [path]
