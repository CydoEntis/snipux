"""Updating a pip or pipx install in place, in a process of its own."""

from __future__ import annotations

import subprocess

from PySide6.QtCore import (
    QCoreApplication, QObject, QProcess, QProcessEnvironment, Signal,
)

from snipux import log, updates
from snipux.i18n import tr

# What pip says beside the point, after the line that matters.
_ASIDES = ("[notice]", "note:", "hint:", "warning:", "WARNING:")
# How long quitting waits for pip to finish rather than kill it.
_QUIT_WAIT_MS = 180_000
# What pip's network library says when there is no network.
_OFFLINE = (
    "Failed to establish a new connection",
    "Temporary failure in name resolution",
    "Network is unreachable",
)


class PackageUpgrade(QObject):
    """A `QProcess` rather than a blocking call: pip can take a minute, and
    a tray menu frozen for that long looks like a crash.

    `finished` carries None once the new version is installed, or the
    sentence that says why it was not.
    """

    finished = Signal(object)

    def __init__(self, command: list[str]):
        super().__init__()
        self.command = command
        self._process: QProcess | None = None

    def start(self) -> None:
        process = QProcess(self)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        environment = QProcessEnvironment.systemEnvironment()
        # Nobody is there to answer a prompt, and a line about pip's own
        # updates would be the last thing it says.
        environment.insert("PIP_NO_INPUT", "1")
        environment.insert("PIP_DISABLE_PIP_VERSION_CHECK", "1")
        process.setProcessEnvironment(environment)
        process.finished.connect(self._on_finished)
        process.errorOccurred.connect(self._on_error)
        self._process = process
        QCoreApplication.instance().aboutToQuit.connect(self.let_it_finish)
        process.start(self.command[0], self.command[1:])

    def let_it_finish(self) -> None:
        """Quitting mid-upgrade waits for pip: Qt kills a running child
        when its QProcess goes, and pip stopped between taking the old
        version out and putting the new one in leaves no Snipux at all."""
        process = self._process
        if process is not None and process.state() != QProcess.ProcessState.NotRunning:
            process.waitForFinished(_QUIT_WAIT_MS)

    def by_hand(self) -> str:
        """The command, as it would be typed."""
        return subprocess.list2cmdline(self.command)

    def _on_finished(self, code: int, status: QProcess.ExitStatus) -> None:
        output = self._process.readAll().data().decode(errors="replace")
        if code == 0 and status == QProcess.ExitStatus.NormalExit:
            self.finished.emit(None)
            return
        log.note(f"Note: `{self.by_hand()}` failed:\n{output.strip()[-4000:]}")
        self.finished.emit(failure_reason(output))

    def _on_error(self, error: QProcess.ProcessError) -> None:
        # Every other error is followed by `finished`, which says it.
        if error != QProcess.ProcessError.FailedToStart:
            return
        self.finished.emit(tr(
            "Could not run {program}: {problem}",
            program=self.command[0], problem=self._process.errorString(),
        ))


def failure_reason(output: str) -> str:
    """The line of pip's (or pipx's) output that says what went wrong.

    Its first error rather than its last line: after it come notes, hints
    and the box PEP 668 draws, none of which says what happened.
    """
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if any("externally-managed-environment" in line for line in lines):
        return tr("This Python belongs to your system, which does not let pip change it.")
    if any(sign in line for line in lines for sign in _OFFLINE):
        return updates.OFFLINE
    for line in lines:
        if line.lower().startswith("error:"):
            return line[len("error:"):].strip()
    said = [line for line in lines if not line.startswith(_ASIDES)]
    return said[-1] if said else tr("The update stopped without saying why.")
