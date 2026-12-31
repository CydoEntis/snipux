import gc
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app_support import (
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_transport_state,
    qapp,
)
from conftest import skip_on_windows
from snipux import handoff, output
from snipux.app import delivery
from snipux.app.commands import main
from snipux.app.local_socket import (
    QLocalSocketTransport,
    _Handlers,
    _cannot_listen_message,
)
from snipux.app.transport import ClaimError


class TestWhatTheResidentAcks:
    """Only a request the resident recognised is acked -- a malformed one
    gets the hang-up an older resident would give."""

    @pytest.mark.parametrize(
        "received,acted",
        [(b"I", True), (b"V", True), (b"P/x/shot.png", True), (b"P", False), (b"Ix", False), (b"", False),
         (b"H", True), (b"Q", True), (b"Qx", False), (b"Hx", False)],
    )
    def test_only_a_recognised_request_is_handled(self, received, acted):
        transport = QLocalSocketTransport("snipux-unused")

        handle = transport._recognise(received, _Handlers(
            lambda: None, lambda: None, lambda path: None, lambda editor: None,
            lambda: None, lambda: None,
        ))

        assert (handle is not None) is acted


class TestTheAckAgainstARealResident:
    """The real transport against a stand-in resident in its own process,
    so the wait for the ack is real: a resident that hangs up is one from
    before the editors, and one that is merely slow must get exactly one
    request and no editor opened beside it."""

    @staticmethod
    def _standin(tmp_path, mode):
        name = f"snipux-standin-{mode}-{tmp_path.name}"
        script = Path(__file__).resolve().parent / "standin_resident.py"
        process = subprocess.Popen(
            [sys.executable, str(script), name, mode], stdout=subprocess.PIPE, text=True
        )
        assert process.stdout.readline().strip() == "ready"
        return name, process

    @staticmethod
    def _payloads(process) -> list[str]:
        process.terminate()
        output, _ = process.communicate(timeout=10)
        return [line for line in output.splitlines() if line.startswith("payload")]

    def test_a_slow_ack_opens_nothing_here_and_sends_once(self, tmp_path, monkeypatch):
        name, process = self._standin(tmp_path, "slow")
        opened = []
        monkeypatch.setattr(delivery, "_open_editor_here", lambda **kwargs: opened.append(kwargs) or 0)
        try:
            exit_code = main(["--image-editor"], transport=QLocalSocketTransport(name))
        finally:
            payloads = self._payloads(process)

        assert exit_code == 0
        assert opened == []
        assert payloads == ["payload b'I'"]

    def test_a_hang_up_opens_the_editor_here(self, tmp_path, monkeypatch):
        name, process = self._standin(tmp_path, "old")
        opened = []
        monkeypatch.setattr(delivery, "_open_editor_here", lambda **kwargs: opened.append(kwargs) or 0)
        try:
            started = time.monotonic()
            exit_code = main(["--video-editor"], transport=QLocalSocketTransport(name))
            waited = time.monotonic() - started
        finally:
            payloads = self._payloads(process)

        assert exit_code == 0
        assert opened == [{"path": None, "older": True}]
        assert payloads == ["payload b'V'"]
        # A hang-up is not a timeout: nobody waits out ACK_TIMEOUT_S for it.
        assert waited < handoff.ACK_TIMEOUT_S / 2


class TestQLocalSocketTransportRace:
    def test_try_claim_reports_not_primary_when_listen_loses_the_race(self, monkeypatch):
        # AC: "two presses in quick succession with nothing running produce
        # one running instance, not two." On the Linux target, two
        # near-simultaneous try_claim() calls can both pass the connect
        # probe (neither server is listening yet) and then race into
        # listen() -- Unix domain sockets make exactly one of those two
        # calls fail, per Qt's own documented contract for listen(). This
        # dev machine's QLocalServer doesn't reproduce that exclusivity
        # itself (a real cross-platform difference, not a test flake), so
        # the loser's listen() failure is simulated directly rather than
        # relied upon -- this exercises the same branch a real race on
        # Linux would take: try_claim() must report False, not True, and
        # must not leave `_server` pointing at a server that never actually
        # started listening.
        # The winner answers the loser's second probe, made once its own
        # listen() has failed.
        answers = iter([False, True])
        monkeypatch.setattr(QLocalSocket, "waitForConnected", lambda self, timeout: next(answers))
        monkeypatch.setattr(QLocalServer, "listen", lambda self, name: False)
        transport = QLocalSocketTransport(f"snipux-test-race-{id(self)}")

        assert transport.try_claim() is False
        assert transport._server is None

    def test_try_claim_says_why_when_nobody_answers_and_it_cannot_listen(self, monkeypatch):
        # Neither a resident nor a race: the socket's folder is missing,
        # read-only or too deep. Reporting False sent the request to
        # nobody and exited 0 -- a shortcut that silently did nothing.
        monkeypatch.setattr(QLocalSocket, "waitForConnected", lambda self, timeout: False)
        monkeypatch.setattr(QLocalServer, "listen", lambda self, name: False)
        name = f"snipux-test-deaf-{id(self)}"
        transport = QLocalSocketTransport(name)

        with pytest.raises(ClaimError) as raised:
            transport.try_claim()

        assert handoff.listening_place(name) in str(raised.value)
        assert transport._server is None


class TestTheCannotListenMessage:
    def test_a_socket_path_names_its_folder_to_check(self, monkeypatch):
        folder = os.path.join("some", "deep", "tmp")
        monkeypatch.setattr(
            handoff, "listening_place", lambda name: os.path.join(folder, name)
        )

        message = _cannot_listen_message("snipux-resident")

        assert os.path.join(folder, "snipux-resident") in message
        assert f"Check that {folder} exists" in message

    def test_a_named_pipe_has_no_folder_to_check(self, monkeypatch):
        monkeypatch.setattr(handoff, "listening_place", lambda name: name)

        message = _cannot_listen_message("snipux-resident")

        assert "snipux-resident" in message
        assert "Check that" not in message


@skip_on_windows("a named pipe, not a socket with a path and an owner")
class TestOneResidentPerUser:
    """The socket was one name in /tmp for the whole machine, so a second
    person logged in had no snipux: the first one's answered for both."""

    def _name(self, monkeypatch, tmp_path, *, tmpdir=None, runtime=None):
        for variable, value in (("TMPDIR", tmpdir), ("XDG_RUNTIME_DIR", runtime)):
            if value is None:
                monkeypatch.delenv(variable, raising=False)
            else:
                monkeypatch.setenv(variable, str(value))
        return handoff._server_name()

    def test_it_is_in_the_sessions_own_runtime_folder(self, monkeypatch, tmp_path):
        with tempfile.TemporaryDirectory(prefix="sx", dir="/tmp") as runtime:
            name = self._name(monkeypatch, tmp_path, runtime=runtime)

            assert name == f"{runtime}/snipux-resident"

    def test_without_one_the_user_is_in_the_name(self, monkeypatch, tmp_path):
        names = []
        for user in (1000, 1001):
            monkeypatch.setattr(handoff.os, "getuid", lambda user=user: user)
            names.append(self._name(monkeypatch, tmp_path))

        assert names == ["/tmp/snipux-resident-1000", "/tmp/snipux-resident-1001"]

    def test_a_runtime_folder_that_is_not_ours_is_not_used(self, monkeypatch, tmp_path):
        monkeypatch.setattr(handoff, "is_foreign", lambda path: True)

        assert self._name(monkeypatch, tmp_path, runtime=tmp_path).startswith("/tmp/snipux")

    def test_a_path_too_long_for_a_socket_is_not_used(self, monkeypatch, tmp_path):
        deep = tmp_path / ("x" * 100)
        deep.mkdir()

        assert self._name(monkeypatch, tmp_path, runtime=deep).startswith("/tmp/snipux")

    def test_a_launch_given_its_own_tmpdir_keeps_to_it(self, monkeypatch, tmp_path):
        name = self._name(monkeypatch, tmp_path, tmpdir=tmp_path, runtime="/run/user/7")

        assert Path(name).parent == tmp_path

    def test_a_tmpdir_that_is_just_tmp_does_not_split_it_off(self, monkeypatch, tmp_path):
        with tempfile.TemporaryDirectory(prefix="sx", dir="/tmp") as runtime:
            name = self._name(monkeypatch, tmp_path, tmpdir="/tmp/", runtime=runtime)

            assert name == f"{runtime}/snipux-resident"

    @pytest.fixture
    def addressed(self, monkeypatch, tmp_path):
        """The default name and the old one, both in this test's folder --
        short, as a socket's path must be."""
        with tempfile.TemporaryDirectory(prefix="sx", dir="/tmp") as folder:
            monkeypatch.setenv("TMPDIR", folder)
            name = f"{folder}/new"
            monkeypatch.setattr(handoff, "SERVER_NAME", name)
            monkeypatch.setattr(handoff, "LEGACY_SERVER_NAME", f"{folder}/old")
            yield name, f"{folder}/old"

    def _listen(self, name):
        # Held for the whole test, for the reason `TestHandoff._resident` is.
        self._older = QLocalSocketTransport(name)
        assert self._older.try_claim()
        heard = []
        self._older.listen(
            lambda: heard.append("snip"), lambda: None, lambda path: None, lambda editor: None
        )
        return heard

    @staticmethod
    def _wait_for(heard):
        deadline = time.monotonic() + 10
        while not heard and time.monotonic() < deadline:
            QTest.qWait(10)

    def test_a_resident_left_by_an_upgrade_is_found_and_not_joined(self, addressed):
        new, old = addressed
        heard = self._listen(old)

        launch = QLocalSocketTransport(new)

        assert launch.try_claim() is False
        launch.send_snip_request()
        self._wait_for(heard)
        assert heard == ["snip"]
        assert os.path.exists(old), "the old resident's socket must be left alone"

    def test_forwarding_finds_it_too(self, addressed):
        new, old = addressed
        heard = self._listen(old)

        assert handoff.forward(["--snip"], server_name=new) is True
        self._wait_for(heard)
        assert heard == ["snip"]

    def test_somebody_elses_socket_is_never_connected_to(self, addressed, monkeypatch):
        new, old = addressed
        self._listen(old)
        monkeypatch.setattr(handoff.os, "getuid", lambda: os.geteuid() + 1)

        assert old not in handoff.addresses(new)
        assert handoff.forward(["--snip"], server_name=new) is False


class TestListeningPlace:
    def test_is_the_socket_path_where_there_are_unix_sockets(self, monkeypatch):
        monkeypatch.setattr(
            handoff.socket, "AF_UNIX", getattr(handoff.socket, "AF_UNIX", 1), raising=False
        )

        assert handoff.listening_place("snipux-x") == handoff.socket_path("snipux-x")

    def test_is_the_bare_name_for_a_named_pipe(self, monkeypatch):
        monkeypatch.delattr(handoff.socket, "AF_UNIX", raising=False)

        assert handoff.listening_place("snipux-x") == "snipux-x"


class TestTransportSingleInstance:
    def test_first_launch_claims_and_forwards_nothing(self):
        state = make_transport_state()
        transport = FakeTransport(state)

        assert transport.try_claim() is True
        assert state["forwarded_requests"] == 0

    def test_second_launch_fails_to_claim_and_forwards_a_request(self):
        state = make_transport_state()
        first = FakeTransport(state)
        second = FakeTransport(state)
        first.try_claim()

        assert second.try_claim() is False

        second.send_snip_request()
        assert state["forwarded_requests"] == 1

    def test_forwarded_request_reaches_the_primarys_listener(self):
        state = make_transport_state()
        first = FakeTransport(state)
        second = FakeTransport(state)
        first.try_claim()
        received = []
        first.listen(lambda: received.append(True), lambda: None, lambda path: None, lambda editor: None)

        second.try_claim()
        second.send_snip_request()

        assert received == [True]

    def test_forwarded_settings_request_reaches_the_primarys_listener(self):
        state = make_transport_state()
        first = FakeTransport(state)
        second = FakeTransport(state)
        first.try_claim()
        received = []
        first.listen(lambda: None, lambda: received.append(True), lambda path: None, lambda editor: None)

        second.try_claim()
        second.send_settings_request()

        assert received == [True]

    def test_forwarded_open_request_reaches_the_primarys_listener(self):
        state = make_transport_state()
        first = FakeTransport(state)
        second = FakeTransport(state)
        first.try_claim()
        received = []
        first.listen(lambda: None, lambda: None, lambda path: received.append(path), lambda editor: None)

        second.try_claim()
        second.send_open_request(Path("/tmp/shot.png"))

        assert received == [Path("/tmp/shot.png")]


class TestSnipRequestProtocol:
    """A liveness probe and a capture request both connect; only one of them
    means "take a snip".
    """

    def test_a_bare_connection_is_not_a_request(self, tmp_path):
        # try_claim() probes by connecting. When a connection alone was the
        # request, every probe fired a capture on the resident -- including
        # --snip's own probe moments before its real request, which is why
        # one keypress delivered two.
        name = f"snipux-test-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        fired = []
        server.listen(lambda: fired.append(True), lambda: None, lambda path: None, lambda editor: None)

        probe = QLocalSocketTransport(name)
        assert probe.try_claim() is False  # the probe connects, then gives up
        QApplication.processEvents()
        QTest.qWait(50)
        QApplication.processEvents()

        assert fired == [], "a liveness probe must not trigger a capture"

    def test_a_connection_outlives_the_garbage_collector(self, tmp_path):
        # It crashed the process: the collector took the handler from under
        # a connection that had not sent anything yet.
        name = f"snipux-test-gc-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        fired = []
        server.listen(lambda: fired.append(True), lambda: None, lambda path: None, lambda editor: None)
        client = QLocalSocket()
        client.connectToServer(name)
        assert client.waitForConnected(500)
        QTest.qWait(50)

        gc.collect()
        client.write(QLocalSocketTransport._REQUEST_BYTE)
        client.flush()
        QTest.qWait(100)

        assert fired == [True]

    @skip_on_windows(
        "Client and server in one process. On Windows' named-pipe "
        "QLocalSocket backend a write only completes when the event loop "
        "runs, and the client socket in `_send()` is gone before it does, "
        "so the byte never leaves. A real launcher is another process; "
        "test_another_process_gets_an_ack_for_an_editor_request covers "
        "that path on Windows too."
    )
    def test_a_real_request_is_delivered(self, tmp_path):
        name = f"snipux-test-req-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        fired = []
        server.listen(lambda: fired.append(True), lambda: None, lambda path: None, lambda editor: None)

        client = QLocalSocketTransport(name)
        client.send_snip_request()
        for _ in range(20):
            QApplication.processEvents()
            QTest.qWait(20)
            if fired:
                break

        assert fired == [True]

    @skip_on_windows(
        "Same nested-wait timing gap test_a_real_request_is_delivered "
        "documents for the snip byte -- the settings byte goes through the "
        "identical _accept() path, on the identical Windows named-pipe "
        "backend."
    )
    def test_a_settings_request_is_delivered_and_never_fires_a_snip(self, tmp_path):
        # SNX-78: --settings and --snip share one connection handler
        # (`_accept()`), dispatching on which byte arrived -- proving the
        # settings byte reaches `on_settings_request`, and only that
        # callback, is what proves the dispatch (not just the byte) is
        # correct.
        name = f"snipux-test-settings-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        snip_fired, settings_fired = [], []
        server.listen(
            lambda: snip_fired.append(True),
            lambda: settings_fired.append(True),
            lambda path: None,
            lambda editor: None,
        )

        client = QLocalSocketTransport(name)
        client.send_settings_request()
        for _ in range(20):
            QApplication.processEvents()
            QTest.qWait(20)
            if settings_fired:
                break

        assert settings_fired == [True]
        assert snip_fired == []

    @skip_on_windows(
        "Same nested-wait timing gap test_a_real_request_is_delivered "
        "documents for the snip byte -- an open request goes through the "
        "identical _accept() path, on the identical Windows named-pipe "
        "backend."
    )
    def test_an_open_request_is_delivered_and_never_fires_a_snip_or_settings(self, tmp_path):
        name = f"snipux-test-open-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        snip_fired, settings_fired, opened = [], [], []
        server.listen(
            lambda: snip_fired.append(True),
            lambda: settings_fired.append(True),
            lambda path: opened.append(path),
            lambda editor: None,
        )

        client = QLocalSocketTransport(name)
        target = tmp_path / "shot.png"
        client.send_open_request(target)
        for _ in range(20):
            QApplication.processEvents()
            QTest.qWait(20)
            if opened:
                break

        assert opened == [target]
        assert snip_fired == []
        assert settings_fired == []

    @pytest.mark.parametrize("editor", ["image", "video"])
    def test_another_process_gets_an_ack_for_an_editor_request(self, tmp_path, editor):
        # From a second process, so this one's event loop can run the
        # resident's side while the client waits for the ack.
        name = f"snipux-test-ack-{editor}-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        heard = []
        server.listen(lambda: None, lambda: None, lambda path: None, heard.append)
        root = Path(__file__).resolve().parent.parent
        code = (
            f"import sys; sys.path.insert(0, {str(root)!r}); "
            "from PySide6.QtCore import QCoreApplication; qt = QCoreApplication([]); "
            "from snipux.app.local_socket import QLocalSocketTransport; "
            f"print(QLocalSocketTransport({name!r}).send_editor_request({editor!r}))"
        )
        client = subprocess.Popen(
            [sys.executable, "-c", code], cwd=root, stdout=subprocess.PIPE, text=True
        )
        deadline = time.monotonic() + 30
        while client.poll() is None and time.monotonic() < deadline:
            QApplication.processEvents()
            QTest.qWait(10)

        assert client.stdout.read().strip() == "Delivery.ACKNOWLEDGED"
        assert heard == [editor]

    def test_the_ack_outlives_a_launcher_slow_to_read_it(self, tmp_path):
        # A resident that hangs up first takes the ack with it on Windows,
        # so the launcher is the one that does.
        name = f"snipux-test-slow-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        heard = []
        server.listen(lambda: None, lambda: None, lambda path: None, heard.append)
        root = Path(__file__).resolve().parent.parent
        code = (
            f"import sys, time; sys.path.insert(0, {str(root)!r}); "
            "from PySide6.QtCore import QCoreApplication; qt = QCoreApplication([]); "
            "from snipux import handoff; "
            "from snipux.app.local_socket import QLocalSocketTransport; "
            f"s = QLocalSocketTransport({name!r})._connect(); "
            "s.write(handoff.EDITOR_REQUESTS['image']); s.waitForBytesWritten(1000); "
            "time.sleep(1); "
            "print(s.state() == s.LocalSocketState.ConnectedState, "
            "bool(s.bytesAvailable()) or s.waitForReadyRead(5000), bytes(s.readAll()))"
        )
        client = subprocess.Popen(
            [sys.executable, "-c", code], cwd=root, stdout=subprocess.PIPE, text=True
        )
        deadline = time.monotonic() + 30
        while client.poll() is None and time.monotonic() < deadline:
            QApplication.processEvents()
            QTest.qWait(10)

        assert client.stdout.read().strip() == f"True True {handoff.ACK!r}"
        assert heard == ["image"]

    @skip_on_windows(
        "Same nested-wait timing gap test_a_real_request_is_delivered "
        "documents for the snip byte -- an editor request goes through the "
        "identical _accept() path, on the identical Windows named-pipe "
        "backend."
    )
    @pytest.mark.parametrize("editor", ["image", "video"])
    def test_an_editor_request_is_delivered_and_nothing_else(self, tmp_path, editor):
        name = f"snipux-test-editor-{editor}-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        heard = []
        server.listen(
            lambda: heard.append("snip"),
            lambda: heard.append("settings"),
            lambda path: heard.append(path),
            heard.append,
        )

        # Its ack cannot arrive while this one thread is blocked waiting
        # for it -- `test_a_resident_acknowledges_an_editor_request` waits
        # from a second process instead.
        QLocalSocketTransport(name).send_editor_request(editor)
        for _ in range(20):
            QApplication.processEvents()
            QTest.qWait(20)
            if heard:
                break

        assert heard == [editor]
