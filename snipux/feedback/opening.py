"""Opening the feedback page, filled in, in the user's browser.

The newest part of `crash.log`, and of `snipux.log` (the failures snipux
handled and noted, see log.py), can hold file paths with the user's name
in them. Send feedback asks before adding them. Report this crash adds
only the crash log, because that is what the user just asked to report;
either way the browser shows all of it before anything is sent.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QMessageBox

from snipux.feedback import about, form
from snipux.i18n import tr
from snipux.winchrome import asking


def send_feedback(crash_log_path: Path, notes_path: Path | None = None) -> str:
    """Ask about the logs if there are any, then open the feedback page.
    Returns the URL it opened."""
    crash_log = read_log(crash_log_path)
    notes = read_log(notes_path) if notes_path is not None else ""
    if (crash_log or notes) and not ask_to_include_log():
        crash_log = notes = ""
    return open_in_browser(form.feedback_url(about.this_computer(), crash_log, notes))


def report_crash(crash_log_path: Path) -> str:
    """Open the feedback page as a bug report, with the end of the crash
    log in it: the version, the OS and the log, nothing else. Returns the
    URL it opened."""
    crash_log = read_log(crash_log_path)
    return open_in_browser(
        form.feedback_url(about.this_computer(), crash_log, kind=form.BUG)
    )


def read_log(path: Path) -> str:
    """The log's text, or empty when there is no log or nothing in it."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text if text.strip() else ""


def ask_to_include_log() -> bool:
    answer = asking.question(
        None,
        tr("Send feedback"),
        tr(
            "Add the most recent part of Snipux's error log to the report?\n\n"
            "It can contain file paths that include your user name. You will see "
            "the whole report in your browser before anything is sent."
        ),
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return answer == QMessageBox.StandardButton.Yes


def open_in_browser(url: str) -> str:
    if not QDesktopServices.openUrl(QUrl.fromEncoded(url.encode("ascii"))):
        # No browser, or none this desktop knows of. The report is the link,
        # so nothing is lost by taking it somewhere that has one.
        QGuiApplication.clipboard().setText(url)
        tell_the_link_was_copied()
    return url


def tell_the_link_was_copied() -> None:
    asking.information(
        None,
        tr("Send feedback"),
        tr(
            "Snipux could not open your browser.\n\n"
            "The report's link is on your clipboard: paste it into a browser to "
            "see the report and send it."
        ),
    )
