"""Writing an unhandled exception down, and keeping the process alive."""

from __future__ import annotations

import datetime
import sys
import traceback
from pathlib import Path
from typing import Callable

from snipux import __version__, log, setup_desktop
from snipux.i18n import tr

# A handler that raises on every mouse move raises hundreds of times a
# second, so each distinct traceback is written once per process, and the
# file is cut back to its newest half once it passes this -- small enough to
# attach to a bug report, however long the process ran.
_CRASH_LOG_LIMIT_BYTES = 256 * 1024


def crash_log_path() -> Path:
    """Where an unhandled exception is written down: `crash.log`, beside
    `config.json`, the one folder snipux already keeps its own files in on
    every platform.
    """
    return setup_desktop.config_path().parent / "crash.log"


def install_crash_log(
    log_path: Callable[[], Path] = crash_log_path,
    notify: Callable[[str], None] | None = None,
) -> None:
    """Make an unhandled exception a logged event, not the end of the process.

    An exception escaping a Python override of a Qt virtual --
    `mouseMoveEvent`, `paintEvent`, any slot -- is handed to
    `sys.excepthook` from the event loop. The default hook prints it to a
    stderr that a tray app started from a shortcut does not have: a provider
    missing a method `mouseMoveEvent` called once made Window mode fail with
    nothing on screen and nothing on disk. Writing the traceback to
    `crash_log_path()` gives the user something to attach to a report, and
    the hook never raises, so the process lives.

    Installed only by the process that becomes resident, never at import: a
    test run or a one-shot `--list-backends` has no business changing how the
    interpreter reports errors.

    `log_path` is a callable rather than a path so the location is resolved
    when an exception happens, not when the hook is installed.

    `notify`, when given, also tells the user, once per distinct failure
    (its type and the line that raised it). A
    log alone was not enough: a snip that failed to open looked exactly like
    a hotkey that had stopped working, with nothing on screen to say
    otherwise.
    """
    sys.excepthook = _CrashLog(log_path, notify).record


class _CrashLog:
    """What has been written down and said already, this process."""

    def __init__(
        self, log_path: Callable[[], Path], notify: Callable[[str], None] | None
    ):
        self._log_path = log_path
        self._notify = notify
        self._logged: set[str] = set()
        self._notified: set[tuple[type, str, int]] = set()

    def record(self, exc_type, exc, tb) -> None:
        """`sys.excepthook`. Must not raise: that would put the error back
        in Qt's hands."""
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        if text in self._logged:
            return
        self._logged.add(text)
        _print_to_stderr(text)
        self._write(text)
        self._tell(exc_type, exc, tb)

    def _write(self, text: str) -> None:
        try:
            path = self._log_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            _trim_crash_log(path)
            stamp = datetime.datetime.now().isoformat(timespec="seconds")
            with path.open("a", encoding="utf-8") as crash_log:
                crash_log.write(f"--- {stamp} snipux {__version__}\n{text}\n")
        except OSError:
            pass

    def _tell(self, exc_type, exc, tb) -> None:
        # One notice per failure, where a failure is its type and the line
        # that raised it: a message that changes each time (a position in a
        # paint error) would otherwise be a balloon per frame. Not the type
        # alone -- in a session lasting days the second AttributeError is
        # almost never the first one again, and it was logged and never shown.
        failure = (exc_type, *_raised_at(tb))
        if self._notify is None or failure in self._notified:
            return
        self._notified.add(failure)
        try:
            self._notify(
                tr(
                    "Something went wrong: {error}. Details are in {log}.",
                    error=exc, log=self._log_path(),
                )
            )
        except Exception as notify_error:  # noqa: BLE001 - must not leave the hook
            # The log already has the original.
            log.note(f"Note: could not show the error notice: {notify_error}")


def _print_to_stderr(text: str) -> None:
    # None under pythonw and the windowless launcher, which have no
    # console to write to.
    if sys.stderr is None:
        return
    try:
        sys.stderr.write(text)
    except (OSError, ValueError):
        pass


def _raised_at(tb) -> tuple[str, int]:
    """The file and line an exception was raised from: the innermost frame
    of its traceback, or nowhere for one that has none."""
    frames = traceback.extract_tb(tb)
    if not frames:
        return ("", 0)
    return (frames[-1].filename, frames[-1].lineno or 0)


def _trim_crash_log(path: Path) -> None:
    """Cut `path` back to its newest half once it passes the limit, starting
    at an entry boundary so the file never opens mid-traceback.
    """
    try:
        if path.stat().st_size <= _CRASH_LOG_LIMIT_BYTES:
            return
    except FileNotFoundError:
        return
    tail = path.read_bytes()[-(_CRASH_LOG_LIMIT_BYTES // 2):]
    boundary = tail.find(b"\n--- ")
    path.write_bytes(tail[boundary + 1:] if boundary != -1 else tail)
