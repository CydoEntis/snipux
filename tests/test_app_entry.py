import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from app_support import (
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    qapp,
)
from conftest import skip_on_windows
from snipux import app, handoff, platform
from snipux.app import entry
from snipux.app.entry import cli, gui
from snipux.app.local_socket import QLocalSocketTransport
from snipux.app.transport import ClaimError
from snipux.design import tokens


def _stub_dispatch(monkeypatch, argv, *, relaunched=False):
    """Stub everything `cli()`/`gui()` can dispatch to, recording the order
    it was reached in. `reattach_console` is recorded with the keyword it
    was given, since whether a launch joins its parent's console is half of
    what #52 decides.
    """
    monkeypatch.setattr(sys, "argv", argv)
    calls = []
    monkeypatch.setattr(
        entry, "reattach_console", lambda **kwargs: calls.append(("reattach", kwargs))
    )
    monkeypatch.setattr(entry, "main", lambda: calls.append("main") or 0)
    monkeypatch.setattr(
        entry, "run_resident_app", lambda: calls.append("run_resident_app") or 0
    )
    monkeypatch.setattr(
        platform.current,
        "relaunch_without_console",
        lambda: calls.append("relaunch") or relaunched,
    )
    return calls


class TestCli:
    """`reattach_console` (SNX-100) is stubbed out in every test here, the
    same reasoning `TestWindowsHotkeyIntegration` already applies to
    `RegisterHotKey`: it is a real Win32 call on whatever machine runs this
    suite, and cli() must reach it on every dispatch path without this
    file's own assertions depending on (or corrupting) this process's
    actual stdout/stderr. `relaunch_without_console` is stubbed for the
    same reason -- on Windows it would really start a process.
    """

    def test_dispatches_to_main_when_given_arguments(self, monkeypatch):
        calls = _stub_dispatch(monkeypatch, ["snipux", "--list-backends"])

        cli()

        assert calls == [("reattach", {"attach": True}), "main"]

    def test_dispatches_to_run_resident_app_when_given_none(self, monkeypatch):
        calls = _stub_dispatch(monkeypatch, ["snipux"])

        cli()

        assert calls == [("reattach", {"attach": False}), "relaunch", "run_resident_app"]

    def test_a_launch_handed_to_the_stable_install_ends_with_its_exit_code(self, monkeypatch):
        # The portable Windows exe finishes every launch from the folder
        # build it installed. Doing the work here as well would be two.
        calls = _stub_dispatch(monkeypatch, ["snipux", "--list-backends"])
        handed = []
        monkeypatch.setattr(
            platform.current,
            "hand_off_to_stable_install",
            lambda arguments: handed.append(arguments) or 3,
        )

        assert cli() == 3
        assert handed == [["--list-backends"]]
        assert calls == []

    def test_mcp_serves_without_the_console_or_the_hand_off(self, monkeypatch):
        # Its stdin and stdout are the protocol: joining a console would send
        # replies to a terminal, and the portable exe's hand-off would start a
        # second process the client never spoke to.
        calls = _stub_dispatch(monkeypatch, ["snipux", "mcp"])
        monkeypatch.setattr(
            platform.current,
            "hand_off_to_stable_install",
            lambda arguments: calls.append("hand off") or 3,
        )
        monkeypatch.setattr(entry.hostenv, "install", lambda: calls.append("hostenv"))
        import snipux.mcp

        monkeypatch.setattr(snipux.mcp, "run", lambda: calls.append("mcp") or 0)

        assert cli() == 0
        assert calls == ["hostenv", "mcp"]

    def test_mcp_with_anything_after_it_is_left_to_the_cli(self, monkeypatch):
        calls = _stub_dispatch(monkeypatch, ["snipux", "mcp", "--verbose"])
        monkeypatch.setattr(platform.current, "hand_off_to_stable_install", lambda arguments: None)

        cli()

        assert calls == [("reattach", {"attach": True}), "main"]

    def test_mcp_is_never_forwarded_to_the_resident(self):
        assert handoff.forward(["mcp"], server_name="/nonexistent/snipux-test") is False

    def test_a_launch_that_is_not_handed_off_carries_on(self, monkeypatch):
        calls = _stub_dispatch(monkeypatch, ["snipux", "--list-backends"])
        monkeypatch.setattr(
            platform.current, "hand_off_to_stable_install", lambda arguments: None
        )

        assert cli() == 0
        assert calls == [("reattach", {"attach": True}), "main"]

    def test_reattaches_the_console_before_dispatching(self, monkeypatch):
        # Order matters (SNX-100's own acceptance criterion): main()/
        # run_resident_app() may print before returning, so the console
        # must already be sorted out by the time either one is reached.
        calls = _stub_dispatch(monkeypatch, ["snipux"])

        cli()

        assert calls[0][0] == "reattach"

    def test_a_relaunched_bare_launch_returns_without_becoming_resident(self, monkeypatch):
        # #52: on Windows a bare `snipux` hands the tray app to `snipuxw`
        # and exits, so the console it was typed into can close without
        # closing Snipux. Becoming resident as well would be two copies.
        calls = _stub_dispatch(monkeypatch, ["snipux"], relaunched=True)

        assert cli() == 0
        assert "run_resident_app" not in calls

    def test_a_launch_that_cannot_claim_says_so_and_fails(self, monkeypatch, capsys):
        _stub_dispatch(monkeypatch, ["snipux"])

        def cannot_claim():
            raise ClaimError("Snipux can't start: it could not listen at /x/snipux.")

        monkeypatch.setattr(entry, "run_resident_app", cannot_claim)
        shown = []
        monkeypatch.setattr(
            QMessageBox, "warning", lambda parent, title, text: shown.append(text)
        )

        assert cli() == 1
        assert "could not listen at /x/snipux" in capsys.readouterr().err
        assert shown == ["Snipux can't start: it could not listen at /x/snipux."]

    def test_a_command_is_never_relaunched(self, monkeypatch):
        # `--update`/`--setup`/`--help` print where they were typed. A
        # detached process has nowhere to print to.
        calls = _stub_dispatch(monkeypatch, ["snipux", "--update"], relaunched=True)

        cli()

        assert "relaunch" not in calls
        assert calls[-1] == "main"

    def test_only_a_command_joins_the_parent_console(self, monkeypatch):
        # #52: a resident app attached to a terminal's console is ended
        # when that terminal closes -- the bug, reached from the inside.
        with_arguments = _stub_dispatch(monkeypatch, ["snipux", "--snip"])
        cli()
        without_arguments = _stub_dispatch(monkeypatch, ["snipux"])
        cli()

        assert with_arguments[0] == ("reattach", {"attach": True})
        assert without_arguments[0] == ("reattach", {"attach": False})


class TestGui:
    """`gui()` is `snipuxw`, the windowless launcher (#52): what the Windows
    shortcuts run and what a bare `snipux` hands off to.
    """

    def test_dispatches_like_cli_when_given_arguments(self, monkeypatch):
        calls = _stub_dispatch(monkeypatch, ["snipuxw", "--list-backends"])

        gui()

        assert calls == [("reattach", {"attach": True}), "main"]

    def test_becomes_resident_itself_and_never_relaunches(self, monkeypatch):
        # It is the thing a relaunch starts; relaunching from here would
        # only start another copy of itself, forever.
        calls = _stub_dispatch(monkeypatch, ["snipuxw"], relaunched=True)

        gui()

        assert calls == [("reattach", {"attach": False}), "run_resident_app"]


class TestEntryPoints:
    """pyproject.toml's entry points are the only thing that makes `snipux`
    and `snipuxw` exist, and a typo there ships an exe that dies on import
    -- nothing else in the suite would ever run it.
    """

    def _entry_points(self):
        tomllib = pytest.importorskip("tomllib", reason="tomllib is Python 3.11+")
        pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
        project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
        return project["scripts"], project["gui-scripts"]

    def test_the_console_and_windowless_launchers_are_both_declared(self):
        scripts, gui_scripts = self._entry_points()

        assert scripts == {"snipux": "snipux.handoff:cli"}
        assert gui_scripts == {"snipuxw": "snipux.handoff:gui"}

    def test_every_entry_point_resolves_to_a_callable(self):
        import importlib

        scripts, gui_scripts = self._entry_points()

        for target in [*scripts.values(), *gui_scripts.values()]:
            module_name, _, attribute = target.partition(":")
            assert callable(getattr(importlib.import_module(module_name), attribute)), target


_NO_SOCKET_FILE = (
    "QLocalServer is a named pipe on Windows, not a socket file the handoff can "
    "reach -- a request there always takes the full path, which is tested elsewhere"
)


class TestHandoff:
    """A request from `snipux --snip` or `--settings`, with a snipux already
    running, is forwarded over the resident's own socket without Qt. The
    shortcut's process used to import the whole app and build a
    QApplication before sending one byte: a third of the time a snip took
    to appear.
    """

    def _resident(self, tmp_path):
        name = f"snipux-handoff-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        # Held for the whole test. Nothing else references it except a cycle
        # through its own signal connections, so it lived only until the next
        # garbage collection -- which then deleted its socket file, and
        # `handoff.forward` found nothing to connect to. Whether that fell
        # between this and the forward was luck, and a change elsewhere that
        # merely allocated a few more objects moved it onto CI.
        self._server = server
        heard = []
        server.listen(
            lambda: heard.append("snip"),
            lambda: heard.append("settings"),
            lambda path: heard.append(("open", path)),
            lambda editor: heard.append(("editor", editor)),
            lambda: heard.append("history"),
            lambda: heard.append("quit"),
        )
        return name, heard

    @staticmethod
    def _settle():
        QApplication.processEvents()
        QTest.qWait(50)
        QApplication.processEvents()

    @skip_on_windows(_NO_SOCKET_FILE)
    @pytest.mark.parametrize(
        "argument,expected",
        [
            ("--snip", "snip"),
            ("--settings", "settings"),
        ],
    )
    def test_a_request_reaches_a_running_resident(self, tmp_path, argument, expected):
        name, heard = self._resident(tmp_path)

        assert handoff.forward([argument], server_name=name) is True
        self._settle()

        assert heard == [expected]

    @skip_on_windows(_NO_SOCKET_FILE)
    def test_a_path_reaches_a_running_resident(self, tmp_path):
        name, heard = self._resident(tmp_path)
        target = tmp_path / "shot.png"
        target.write_bytes(b"")

        assert self._forward_from_another_process(name, [str(target)]) == "True"
        assert heard == [("open", target)]

    @skip_on_windows(_NO_SOCKET_FILE)
    def test_a_relative_path_arrives_absolute(self, tmp_path, monkeypatch):
        name, heard = self._resident(tmp_path)
        (tmp_path / "shot.png").write_bytes(b"")

        assert self._forward_from_another_process(name, ["shot.png"], cwd=tmp_path) == "True"
        assert heard == [("open", tmp_path / "shot.png")]

    @skip_on_windows(
        "Same nested-wait timing gap TestSnipRequestProtocol."
        "test_a_real_request_is_delivered documents: with server and client "
        "in one process, Windows' named-pipe backend misses the flushed "
        "bytes. The wire format this proves is the same bytes on every OS."
    )
    def test_a_windows_style_path_survives_the_wire_intact(self, tmp_path):
        # handoff.forward()'s own os.path.abspath() is POSIX-flavoured on
        # this runner (it would prepend a Linux cwd to a "C:\..." string,
        # which is not what proves anything about the wire format) -- what
        # this is really about is QLocalSocketTransport's own half of the
        # protocol: a path carried as os.fsencode/os.fsdecode bytes, not
        # text, arrives unchanged whatever OS's shape it has.
        name = f"snipux-handoff-windows-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        heard = []
        server.listen(lambda: None, lambda: None, lambda path: heard.append(path), lambda editor: None)
        client = QLocalSocketTransport(name)
        windows_path = Path(r"C:\Users\Cody\My Pictures\shot from a friend.png")

        client.send_open_request(windows_path)
        self._settle()

        assert heard == [windows_path]

    @skip_on_windows(_NO_SOCKET_FILE)
    def test_forwarding_loads_neither_qt_nor_the_app(self, tmp_path):
        name, heard = self._resident(tmp_path)
        code = (
            "import sys; from snipux import handoff; "
            f"delivered = handoff.forward(['--snip'], server_name={name!r}); "
            "loaded = sorted(m for m in sys.modules "
            "if m.startswith(('PySide6', 'snipux.app', 'snipux.overlay'))); "
            "print(delivered, loaded)"
        )
        root = Path(__file__).resolve().parent.parent

        result = subprocess.run(
            [sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=30
        )
        self._settle()

        assert result.stdout.strip() == "True []", result.stderr
        assert heard == ["snip"]

    def _forward_from_another_process(self, name, arguments, cwd=None) -> str:
        """`handoff.forward` from a second process, with this one's event
        loop running meanwhile: a request that waits for the resident's ack
        cannot get it from a resident blocked in the same thread."""
        root = Path(__file__).resolve().parent.parent
        code = (
            f"import sys; sys.path.insert(0, {str(root)!r}); from snipux import handoff; "
            f"print(handoff.forward({arguments!r}, server_name={name!r}))"
        )
        client = subprocess.Popen(
            [sys.executable, "-c", code], cwd=cwd or root, stdout=subprocess.PIPE, text=True
        )
        deadline = time.monotonic() + 20
        while client.poll() is None and time.monotonic() < deadline:
            QApplication.processEvents()
            QTest.qWait(10)
        self._settle()
        return client.stdout.read().strip()

    @skip_on_windows(_NO_SOCKET_FILE)
    @pytest.mark.parametrize("flag,editor", [("--editor", "image"), ("--video-editor", "video")])
    def test_a_resident_acknowledges_an_editor_request(self, tmp_path, flag, editor):
        name, heard = self._resident(tmp_path)

        assert self._forward_from_another_process(name, [flag]) == "True"
        assert heard == [("editor", editor)]

    @skip_on_windows(_NO_SOCKET_FILE)
    @pytest.mark.parametrize("request_", ["history", "quit"])
    def test_a_resident_acknowledges_history_and_quit(self, tmp_path, request_):
        name, heard = self._resident(tmp_path)

        assert self._forward_from_another_process(name, [f"--{request_}"]) == "True"
        assert heard == [request_]

    def test_nothing_listening_is_not_delivered(self, tmp_path):
        assert handoff.forward(["--snip"], server_name=f"snipux-nobody-{tmp_path.name}") is False

    @skip_on_windows(_NO_SOCKET_FILE)
    def test_a_socket_file_left_by_a_resident_that_died_is_not_delivered(self, tmp_path):
        name = f"snipux-stale-{tmp_path.name}"
        path = handoff.socket_path(name)
        stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stale.bind(path)
        stale.close()
        try:
            assert handoff.forward(["--snip"], server_name=name) is False
        finally:
            os.unlink(path)

    @pytest.mark.parametrize(
        "arguments", [[], ["--snip", "--settings"], ["--list-backends"], ["--update"]]
    )
    def test_only_a_lone_request_is_forwarded(self, monkeypatch, arguments):
        def refuse(*args, **kwargs):
            raise AssertionError("only a lone request may reach the socket")

        monkeypatch.setattr(
            handoff, "socket", SimpleNamespace(AF_UNIX=1, SOCK_STREAM=1, socket=refuse)
        )

        assert handoff.forward(arguments) is False

    @pytest.mark.parametrize("name", ["typo.png", "notes.txt"])
    def test_a_path_the_cli_must_explain_is_not_forwarded(self, monkeypatch, tmp_path, name):
        # A missing file, or one no editor opens, goes to the full CLI so
        # the error lands in the terminal it was typed into.
        def refuse(*args, **kwargs):
            raise AssertionError("this path belongs to the full CLI")

        monkeypatch.setattr(
            handoff, "socket", SimpleNamespace(AF_UNIX=1, SOCK_STREAM=1, socket=refuse)
        )
        (tmp_path / "notes.txt").write_text("not a picture")

        assert handoff.forward([str(tmp_path / name)]) is False

    @staticmethod
    def _capture_payloads(monkeypatch, reply: bytes | None = handoff.ACK) -> list:
        """`reply` is what the resident sends back: the ack, b"" for a
        hang-up, or None for silence until the timeout."""
        sent = []

        class Connection:
            def __init__(self, *args):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def settimeout(self, seconds):
                pass

            def connect(self, path):
                pass

            def sendall(self, payload):
                sent.append(payload)

            def recv(self, size):
                if reply is None:
                    raise TimeoutError("no ack")
                return reply[:size]

        monkeypatch.setattr(
            handoff, "socket", SimpleNamespace(AF_UNIX=1, SOCK_STREAM=1, socket=Connection)
        )
        return sent

    @pytest.mark.parametrize(
        "flag,byte", [("--editor", b"I"), ("--image-editor", b"I"), ("--video-editor", b"V")]
    )
    def test_an_editor_flag_alone_asks_for_that_editor(self, monkeypatch, flag, byte):
        sent = self._capture_payloads(monkeypatch)

        assert handoff.forward([flag]) is True
        assert sent == [byte]

    def test_an_editor_flag_with_a_file_opens_the_file(self, monkeypatch, tmp_path):
        # What a desktop entry's `Exec=snipux --editor %f` runs when
        # it is handed a file.
        sent = self._capture_payloads(monkeypatch)
        target = tmp_path / "clip.mp4"
        target.write_bytes(b"")

        assert handoff.forward(["--editor", str(target)]) is True
        assert sent == [handoff.ROUTED_OPEN_PREFIX + os.fsencode(str(target))]

    @pytest.mark.parametrize("arguments", [["--image-editor"], ["shot.png"]])
    def test_a_resident_that_does_not_acknowledge_takes_the_full_path(
        self, monkeypatch, tmp_path, arguments
    ):
        # A resident from before the editors drops these without a word.
        monkeypatch.chdir(tmp_path)
        (tmp_path / "shot.png").write_bytes(b"")
        self._capture_payloads(monkeypatch, reply=b"")

        assert handoff.forward(arguments) is False

    def test_a_busy_resident_is_not_sent_the_request_twice(self, monkeypatch, capsys):
        # True, so the full CLI does not resend it: the resident has it.
        sent = self._capture_payloads(monkeypatch, reply=None)

        assert handoff.forward(["--image-editor"]) is True
        assert sent == [b"I"]
        assert "busy" in capsys.readouterr().err

    def test_a_snip_still_needs_no_ack(self, monkeypatch):
        sent = self._capture_payloads(monkeypatch, reply=b"")

        assert handoff.forward(["--snip"]) is True
        assert sent == [handoff.SNIP_REQUEST]

    def test_a_flag_after_an_editor_flag_is_not_a_file(self, monkeypatch):
        # `--image-editor --snip` is an argparse error, not a snip.
        sent = self._capture_payloads(monkeypatch)

        assert handoff.forward(["--image-editor", "--snip"]) is False
        assert sent == []

    def test_its_suffix_copy_matches_the_editors(self):
        assert set(handoff._OPENABLE_SUFFIXES) == set(
            tokens.EDITOR_IMAGE_SUFFIXES + tokens.EDITOR_RECORDING_SUFFIXES
        )

    @pytest.mark.parametrize("entry", ["cli", "gui"])
    def test_an_undelivered_request_takes_the_full_path(self, monkeypatch, entry):
        monkeypatch.setattr(handoff, "forward", lambda arguments: False)
        monkeypatch.setattr(app, entry, lambda: 7)
        monkeypatch.setattr(handoff.sys, "argv", ["snipux", "--snip"])

        assert getattr(handoff, entry)() == 7

    @pytest.mark.parametrize("entry", ["cli", "gui"])
    def test_a_delivered_request_returns_without_the_full_path(self, monkeypatch, entry):
        def must_not_run():
            raise AssertionError("the full CLI must not run for a delivered request")

        monkeypatch.setattr(handoff, "forward", lambda arguments: True)
        monkeypatch.setattr(app, entry, must_not_run)
        monkeypatch.setattr(handoff.sys, "argv", ["snipux", "--snip"])

        assert getattr(handoff, entry)() == 0


class TestStartingUp:
    """What is left out of it: the tray is up before any of these is loaded."""

    LATER = (
        "snipux.annotate", "snipux.app.updating.window", "snipux.camera",
        "snipux.editor", "snipux.livedraw", "snipux.overlay", "snipux.player",
        "snipux.review", "snipux.scrolling.joining", "snipux.settings",
        "snipux.shapes", "snipux.toolbar", "snipux.tour",
    )

    def _loaded_by(self, statement):
        code = (
            f"import sys; {statement}; "
            f"print(*[name for name in {self.LATER!r} if name in sys.modules])"
        )
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True
        )
        return result.stdout.split()

    def test_no_window_is_loaded_to_start(self):
        assert self._loaded_by("import snipux.app.entry") == []

    def test_every_one_of_them_is_loaded_afterwards(self):
        loaded = self._loaded_by(
            "import snipux.app.entry, snipux.overlay; "
            "from snipux.app.preloading import load_the_windows; load_the_windows()"
        )
        assert loaded == list(self.LATER)
