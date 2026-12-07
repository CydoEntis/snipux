"""The record shortcut in the app: its flags, its request, and the overlay it
opens."""

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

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
    make_transport_state,
    qapp,
)
from conftest import skip_on_windows
from snipux import handoff, platform, setup_desktop
from snipux.app import resident
from snipux.app.commands import main
from snipux.app.controller import AppController
from snipux.app.local_socket import QLocalSocketTransport, _Handlers
from snipux.capture import BackendRegistry
from snipux.overlay import OverlayWindow
from snipux.recording import RecorderRegistry


class TestRecordFlag:
    """`--record` is `--snip` with the overlay opened on its record side:
    what the record shortcut runs.
    """

    def test_forwards_a_record_request_to_an_already_running_instance(self):
        state = make_transport_state()
        state["claimed"] = True

        exit_code = main(["--record"], transport=FakeTransport(state))

        assert exit_code == 0
        assert state["forwarded_record_requests"] == 1
        # Its own request, not a snip that happens to be relabelled.
        assert state["forwarded_requests"] == 0

    def test_starts_a_resident_with_the_overlay_on_record_when_nothing_is_running(
        self, monkeypatch
    ):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        # main() goes on to install_hotkey_listener(), a genuine
        # RegisterHotKey on Windows -- see TestSnipFlag's own note.
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: "Bound Control+Alt+S to start a snip.",
        )
        monkeypatch.setattr(
            type(platform.current), "registered_shortcut", "Control+Alt+S", raising=False
        )
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        state = make_transport_state()

        try:
            exit_code = main(["--record"], registry=registry, transport=FakeTransport(state))

            assert exit_code == 0
            assert state["forwarded_record_requests"] == 0
            assert len(created) == 1
            # Resident, and listening for the next press of either key.
            assert state["primary_on_request"] is not None
            assert state["primary_on_record_request"] is not None
            assert isinstance(created[0].overlay.window, OverlayWindow)
            assert created[0].overlay.window.chooser.kind == "record"
        finally:
            if created and created[0].overlay.window is not None:
                created[0].overlay.window.close()
            if created:
                created[0].tray.qt.hide()

    def test_mutually_exclusive_with_snip(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--record", "--snip"])

        assert excinfo.value.code != 0

    def test_it_takes_no_path(self, tmp_path):
        with pytest.raises(SystemExit):
            main(["--record", str(tmp_path / "shot.png")])


class TestRecordShortcutFlag:
    """`--record-shortcut` modifies `--setup`, the way `--shortcut` does."""

    def test_is_passed_through_to_install_desktop_integration(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: seen.update(kwargs) or 0,
        )

        assert main(["--setup", "--record-shortcut", "Control+Alt+V"]) == 0
        assert seen["record_shortcut"] == "Control+Alt+V"
        assert seen["shortcut"] is None

    def test_off_is_passed_through_as_given(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: seen.update(kwargs) or 0,
        )

        assert main(["--setup", "--record-shortcut", "off"]) == 0
        assert seen["record_shortcut"] == "off"

    def test_setup_alone_does_not_mention_it(self, monkeypatch):
        # So the stored value wins.
        seen = {}
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: seen.update(kwargs) or 0,
        )

        main(["--setup"])

        assert seen == {
            "shortcut": None, "record_shortcut": None, "history_shortcut": None,
        }

    def test_is_rejected_without_setup(self, capsys):
        with pytest.raises(SystemExit) as excinfo:
            main(["--record-shortcut", "Control+Alt+V"])

        assert excinfo.value.code != 0
        assert (
            "--record-shortcut only means anything alongside --setup"
            in capsys.readouterr().err
        )


class TestTheRecordRequestOnTheWire:
    """The record shortcut's byte: sent without Qt by `handoff`, and told
    apart from a snip by the resident.
    """

    def test_record_has_a_byte_of_its_own(self):
        assert handoff.RECORD_REQUEST == b"R"
        assert handoff._REQUESTS["--record"] == handoff.RECORD_REQUEST
        others = [
            handoff.SNIP_REQUEST,
            handoff.SETTINGS_REQUEST,
            handoff.OPEN_REQUEST_PREFIX,
            *handoff.EDITOR_REQUESTS.values(),
            handoff.HISTORY_REQUEST,
            handoff.QUIT_REQUEST,
        ]
        # One byte decides what the resident does, so none may be shared.
        assert handoff.RECORD_REQUEST not in others

    def test_record_with_anything_after_it_is_left_to_the_full_cli(self, tmp_path):
        # Not a request, so nothing is sent whether or not anyone listens.
        name = f"snipux-nobody-{tmp_path.name}"

        assert handoff.forward(["--record", "extra"], server_name=name) is False

    def test_nobody_listening_means_not_delivered(self, tmp_path):
        name = f"snipux-nobody-{tmp_path.name}"

        assert handoff.forward(["--record"], server_name=name) is False

    @pytest.mark.parametrize("received, asked", [(b"R", "record"), (b"S", "snip"), (b"T", "settings")])
    def test_the_resident_tells_the_bytes_apart(self, tmp_path, received, asked):
        heard = []

        self._recognise(tmp_path, received, heard, record=lambda: heard.append("record"))()

        assert heard == [asked]

    def test_a_listener_with_no_record_callback_drops_the_byte(self, tmp_path):
        # Nothing acted on, and never a snip in its place.
        assert self._recognise(tmp_path, b"R", []) is None

    @staticmethod
    def _recognise(tmp_path, received, heard, **more):
        transport = QLocalSocketTransport(f"snipux-recognise-{tmp_path.name}")
        return transport._recognise(
            received,
            _Handlers(
                lambda: heard.append("snip"),
                lambda: heard.append("settings"),
                lambda path: heard.append(path),
                lambda editor: heard.append(editor),
                **more,
            ),
        )

    @skip_on_windows("a named pipe, not a socket with a path")
    def test_handoff_delivers_it_to_a_running_resident(self, tmp_path):
        name = f"snipux-handoff-rec-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        # Held for the whole test -- see TestHandoff._resident.
        self._server = server
        heard = []
        server.listen(
            lambda: heard.append("snip"),
            lambda: heard.append("settings"),
            lambda path: heard.append(("open", path)),
            lambda editor: heard.append(("editor", editor)),
            on_record_request=lambda: heard.append("record"),
        )

        assert handoff.forward(["--record"], server_name=name) is True
        QApplication.processEvents()
        QTest.qWait(50)
        QApplication.processEvents()

        assert heard == ["record"]

    @skip_on_windows(
        "Client and server in one process -- see "
        "TestSnipRequestProtocol.test_a_real_request_is_delivered."
    )
    def test_the_transport_delivers_it_and_never_fires_a_snip(self, tmp_path):
        name = f"snipux-test-rec-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        snips, records = [], []
        server.listen(
            lambda: snips.append(True),
            lambda: None,
            lambda path: None,
            lambda editor: None,
            on_record_request=lambda: records.append(True),
        )

        QLocalSocketTransport(name).send_record_request()
        for _ in range(20):
            QApplication.processEvents()
            QTest.qWait(20)
            if records:
                break

        assert records == [True]
        assert snips == []


class TestTheRecordShortcutOpensOnRecord:
    """`SnipFlow.start(kind="record")`: the same overlay, its chooser's
    switch already on Record.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def test_a_fresh_overlay_opens_on_record(self, make_controller):
        controller = self._controller(make_controller)

        controller.snips.start(kind="record")

        assert controller.overlay.window.chooser.kind == "record"

    def test_start_recording_capture_is_that_call(self, make_controller):
        controller = self._controller(make_controller)

        controller.start_recording_capture()

        assert controller.overlay.window.chooser.kind == "record"

    def test_nothing_is_armed_or_recorded_merely_by_opening(self, make_controller):
        controller = self._controller(make_controller)

        controller.start_recording_capture()

        assert controller.overlay.window.selection.rect is None
        assert controller.overlay.window.recording.armed is False
        assert controller.recording.state.armed is None

    def test_it_does_not_open_on_a_recalled_rectangle(self, make_controller):
        # Last region opens a snip on the rectangle the last one came from.
        # For a recording that would be an offer to film something nobody
        # framed this time.
        setup_desktop.save_last_region((10, 20, 200, 150))
        setup_desktop.save_reuse_last_region(True)
        controller = self._controller(make_controller)

        controller.start_recording_capture()

        assert controller.overlay.window.chooser.kind == "record"
        assert controller.overlay.window.selection.rect is None
        assert controller.overlay.window.selection.recalled is False

    def test_the_snip_after_it_opens_on_stills_again(self, make_controller):
        controller = self._controller(make_controller)
        controller.start_recording_capture()
        controller.overlay.window.close()

        controller.start_capture()

        assert controller.overlay.window.chooser.kind == "stills"

    def test_over_an_overlay_already_up_it_flips_the_switch(self, make_controller):
        controller = self._controller(make_controller)
        controller.start_capture()
        first = controller.overlay.window
        assert first.chooser.kind == "stills"

        controller.start_recording_capture()

        # The same overlay, not a second one.
        assert controller.overlay.window is first
        assert first.chooser.kind == "record"

    def test_the_snip_shortcut_over_a_record_overlay_leaves_it_on_record(
        self, make_controller
    ):
        # A second press only brings the overlay forward. It never undoes
        # a choice already made on it.
        controller = self._controller(make_controller)
        controller.start_recording_capture()

        controller.start_capture()

        assert controller.overlay.window.chooser.kind == "record"

    def test_the_resident_listens_for_record_requests(self, make_controller):
        state = make_transport_state()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(state),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

        state["primary_on_record_request"]()

        assert controller.overlay.window.chooser.kind == "record"

    def test_not_over_one_waiting_out_its_delay(self, make_controller, monkeypatch):
        # What that snip is was settled before the delay began.
        controller = self._controller(make_controller)
        controller.start_capture()
        monkeypatch.setattr(OverlayWindow, "counting_down", True)

        controller.start_recording_capture()

        assert controller.overlay.window.chooser.kind == "stills"


class TestEitherShortcutStopsARecording:
    @staticmethod
    def _recording(make_controller):
        backend = FakeRecordingBackend()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(50, 50, 200, 150))
        return controller, backend

    @pytest.mark.parametrize("pressed", ["start_capture", "start_recording_capture"])
    def test_either_stops_it(self, make_controller, pressed):
        controller, backend = self._recording(make_controller)

        getattr(controller, pressed)()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None
        assert controller.overlay.window is None

    def test_a_record_press_while_it_is_stopping_is_nothing(self, make_controller):
        controller, backend = self._recording(make_controller)
        controller.recording.state.stopping = True

        controller.start_recording_capture()

        assert backend.stop_calls == []
        assert controller.overlay.window is None
