"""`open_in_editor`: handing a file to the Snipux the user runs, with neither
a running Snipux nor a started one -- the door's steps are faked."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QProcess

from mcp_support import call, qapp, solid_picture, tools, words_in  # noqa: F401
from snipux import setup_desktop
from snipux.mcp.tools import EditorDoor
from snipux.mcp.tools import opening


class Door:
    """Records what each step was given."""

    def __init__(self, *, running=True, starts=True):
        self.sent: list[Path] = []
        self.started: list[tuple[list[str], Path]] = []
        self._running = running
        self._starts = starts

    def send(self, path: Path) -> bool:
        self.sent.append(path)
        return self._running

    @staticmethod
    def find_launcher():
        return ["/opt/snipux/snipuxw"], Path("/opt/snipux")

    def start(self, command: list[str], folder: Path) -> bool:
        self.started.append((command, folder))
        return self._starts

    def door(self) -> EditorDoor:
        return EditorDoor(send=self.send, find_launcher=self.find_launcher, start=self.start)


def opened(door: Door, path) -> dict:
    return call(tools(door=door.door()), "open_in_editor", path=str(path))


class TestOpening:
    def test_a_running_snipux_is_sent_the_whole_path(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        solid_picture(tmp_path / "shot.png")
        door = Door()

        result = opened(door, "shot.png")

        assert result["isError"] is False
        assert door.sent == [(tmp_path / "shot.png").resolve()]
        assert door.started == []

    def test_with_none_running_snipux_is_started_with_the_path(self, tmp_path):
        picture = solid_picture(tmp_path / "shot.png")
        door = Door(running=False)

        result = opened(door, picture)

        assert result["isError"] is False
        assert door.started == [
            (["/opt/snipux/snipuxw", str(picture.resolve())], Path("/opt/snipux"))
        ]
        assert "was not running" in words_in(result)

    def test_one_that_cannot_be_started_is_said_so(self, tmp_path):
        picture = solid_picture(tmp_path / "shot.png")

        result = opened(Door(running=False, starts=False), picture)

        assert result["isError"] is True
        assert "could not be started" in words_in(result)

    def test_a_recording_goes_the_same_way(self, tmp_path):
        video = tmp_path / "take.mp4"
        video.write_bytes(b"\0" * 10)
        door = Door()

        assert opened(door, video)["isError"] is False
        assert door.sent == [video.resolve()]

    def test_a_file_snipux_cannot_open_is_refused_before_anything_is_sent(self, tmp_path):
        notes = tmp_path / "notes.txt"
        notes.write_text("hello")
        door = Door()

        result = opened(door, notes)

        assert result["isError"] is True
        assert "not an image or a recording" in words_in(result)
        assert door.sent == []

    def test_a_missing_file_is_refused(self, tmp_path):
        door = Door()

        result = opened(door, tmp_path / "gone.png")

        assert result["isError"] is True
        assert door.sent == []


class TestStartingSnipux:
    def test_the_windowless_launcher_comes_first(self, monkeypatch):
        found = {"snipuxw": Path("/opt/snipux/snipuxw"), "snipux": Path("/opt/snipux/snipux")}
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": found[name]
        )

        assert opening.launcher() == ([str(found["snipuxw"])], found["snipuxw"].parent)

    def test_from_a_checkout_it_is_this_python_running_the_package(self, monkeypatch):
        monkeypatch.setattr(setup_desktop, "find_console_script", lambda name="snipux": None)

        command, folder = opening.launcher()

        assert command[1:] == ["-m", "snipux"]
        assert (folder / "snipux" / "__init__.py").is_file()

    def test_the_new_snipux_has_none_of_this_process_pipes(self, monkeypatch, tmp_path):
        made = []

        class Process(QProcess):
            def startDetached(self):  # noqa: N802 - Qt's name
                made.append(self)
                return True

        monkeypatch.setattr(opening, "QProcess", Process)

        assert opening.start_detached(["/opt/snipux/snipuxw", "a.png"], tmp_path)
        process = made[0]
        assert process.program() == "/opt/snipux/snipuxw"
        assert process.arguments() == ["a.png"]
        assert process.workingDirectory() == str(tmp_path)
        environment = process.processEnvironment()
        assert environment.value("PYINSTALLER_RESET_ENVIRONMENT") == "1"
