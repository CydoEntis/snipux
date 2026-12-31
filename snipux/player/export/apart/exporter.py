"""The window's end of it: starting the other process, and listening to it."""

from __future__ import annotations

import json
import os
import sys

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment

from .... import log, platform
from ....design import PACKAGE_DIR
from ....i18n import tr
from ..base import Export
from .job import Job

_KILLED_MS = 2000


class ApartExport(Export):
    def __init__(self, job: Job, parent: QObject | None = None):
        super().__init__(job.destination, parent)
        # Now: the edit goes on changing in the window it is made in.
        self._job = job.packed()
        self._process: QProcess | None = None
        self._heard = b""

    def start(self) -> None:
        self._process = process = QProcess(self)
        process.setProcessEnvironment(_environment())
        process.readyReadStandardOutput.connect(self._listen)
        process.readyReadStandardError.connect(self._note)
        process.finished.connect(self._on_ended)
        process.errorOccurred.connect(self._on_error)
        process.started.connect(self._hand_over)
        program, *arguments = _command()
        process.start(program, arguments)

    def _hand_over(self) -> None:
        platform.current.give_way(self._process.processId())
        self._process.write(self._job)
        self._process.closeWriteChannel()

    # -- what it says --------------------------------------------------------

    def _listen(self) -> None:
        *lines, self._heard = (
            self._heard + self._process.readAllStandardOutput().data()
        ).split(b"\n")
        for line in lines:
            if line.startswith(b"{") and not self._done:
                self._hear(json.loads(line))

    def _hear(self, said: dict) -> None:
        if "progress" in said:
            self.progressed.emit(said["progress"])
        elif "failed" in said:
            self._fail(said["failed"])
        elif "written" in said:
            # In its place already: the other process put it there.
            self._done = True
            self.finished.emit(said["written"])

    def _note(self) -> None:
        said = self._process.readAllStandardError().data().decode("utf-8", "replace").strip()
        if said:
            log.note(f"export: {said[:400]}")

    def _on_error(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._fail(tr("The export could not be started"))

    def _on_ended(self, *_how) -> None:
        self._listen()
        self._fail(tr("The export stopped unexpectedly"))

    # -- stopping it ---------------------------------------------------------

    def _shut_down(self) -> None:
        process = self._process
        if process is not None and process.state() != QProcess.ProcessState.NotRunning:
            process.kill()
            # So that the file is closed, and can be deleted on Windows.
            process.waitForFinished(_KILLED_MS)
        super()._shut_down()


def _command() -> list[str]:
    if getattr(sys, "frozen", False):
        # `app.entry` answers it; there is no `-m` in a bundle.
        return [sys.executable, "--export-apart"]
    return [sys.executable, "-m", __package__]


def _environment() -> QProcessEnvironment:
    """This process's, a bundle's libraries included: it is the same program.
    A checkout is only found from its own folder without the path."""
    environment = QProcessEnvironment.systemEnvironment()
    if not getattr(sys, "frozen", False):
        paths = [str(PACKAGE_DIR.parent), environment.value("PYTHONPATH")]
        environment.insert("PYTHONPATH", os.pathsep.join(filter(None, paths)))
    return environment
