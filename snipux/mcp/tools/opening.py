"""`open_in_editor`: showing the user a file in Snipux's editor.

Never in this process. It has no tray, and it ends when the AI tool lets it
go, taking any window it showed with it. The file goes to the Snipux the user
runs, as `snipux PATH` sends it: the one already running, or, when there is
none, one started for the purpose, which stays running as the user's own.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QProcess, QProcessEnvironment

import snipux
from snipux import hostenv, setup_desktop

from ..toolbox import Tool, ToolError, text_content
from . import arguments as read
from .notes import tell


def send_to_resident(path: Path) -> bool:
    """Whether the running Snipux took `path`. One that is busy has it, and
    will open it when its event loop comes back."""
    from snipux.app.local_socket import QLocalSocketTransport
    from snipux.app.transport import Delivery

    delivery = QLocalSocketTransport().send_open_request(path)
    # IGNORED is a Snipux from before the editors: what is started instead
    # opens the editor on its own, as `snipux PATH` does beside such a one.
    return delivery in (Delivery.ACKNOWLEDGED, Delivery.NO_ANSWER)


def launcher() -> tuple[list[str], Path]:
    """The command that starts Snipux, and the folder to start it in.

    The windowless launcher first, which on Windows opens no console. A
    launcher's own folder, because Windows will not delete one that a
    process runs in, and this one may run until the user quits it. From a
    checkout there is no launcher, only the package beside this one.
    """
    found = setup_desktop.find_console_script("snipuxw") or setup_desktop.find_console_script()
    if found is not None:
        return [str(found)], found.parent
    checkout = Path(snipux.__file__).resolve().parent.parent
    return [sys.executable, "-m", "snipux"], checkout


def start_detached(command: list[str], folder: Path) -> bool:
    process = QProcess()
    process.setProgram(command[0])
    process.setArguments(command[1:])
    process.setWorkingDirectory(str(folder))
    process.setProcessEnvironment(_child_environment())
    # Not this process's pipes: the AI tool would wait on them for as long as
    # the new Snipux runs.
    for redirect in (
        process.setStandardInputFile,
        process.setStandardOutputFile,
        process.setStandardErrorFile,
    ):
        redirect(QProcess.nullDevice())
    return process.startDetached()


def _child_environment() -> QProcessEnvironment:
    environment = QProcessEnvironment()
    for name, value in hostenv.host_env().items():
        environment.insert(name, value)
    # A PyInstaller build starting itself would otherwise reuse this
    # process's unpacked files, which go when this process ends.
    environment.insert("PYINSTALLER_RESET_ENVIRONMENT", "1")
    return environment


class EditorDoor:
    """Where open_in_editor sends a file. Each step can be swapped, so tests
    neither reach a running Snipux nor start one."""

    def __init__(
        self,
        send: Callable[[Path], bool] = send_to_resident,
        find_launcher: Callable[[], tuple[list[str], Path]] = launcher,
        start: Callable[[list[str], Path], bool] = start_detached,
    ):
        self._send = send
        self._find_launcher = find_launcher
        self._start = start

    def open(self, path: Path) -> str:
        if self._send(path):
            tell(f"sent {path} to Snipux's editor")
            return f"Sent {path} to Snipux, which shows it in its editor."
        command, folder = self._find_launcher()
        if not self._start([*command, str(path)], folder):
            raise ToolError(
                f"Snipux is not running, and it could not be started with {command[0]}. "
                "Ask the user to start Snipux, then try again."
            )
        tell(f"started Snipux to show {path} in its editor")
        return f"Snipux was not running, so it was started to show {path} in its editor."


def open_in_editor(door: EditorDoor, arguments: dict) -> str:
    from snipux.app.openable import unopenable_reason

    # Resolved, so absolute: the Snipux it goes to has a folder of its own.
    path = read.existing_file(arguments, "path")
    reason = unopenable_reason(path)
    if reason is not None:
        raise ToolError(reason)
    return door.open(path)


def open_in_editor_tool(door: EditorDoor | None = None) -> Tool:
    door = door if door is not None else EditorDoor()
    return Tool(
        "open_in_editor",
        "Show the user a picture or a recording in Snipux's editor, on their screen, "
        "where they can look at it, change it and save it: a file one of these "
        "tools wrote, or any other they have. Starts Snipux if it is not running. "
        "Replies once the file has been handed over, not when the user is done.",
        {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "The picture (.png, .jpg ...) or recording (.mp4, .webm ...).",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        lambda arguments: [text_content(open_in_editor(door, arguments))],
    )
