"""Telling the user an unexpected error happened, with a way to report it.

The crash log keeps the process alive and calls this once per distinct
failure. The notice says what went wrong and offers Report this crash, a
button where the desktop shows them and a click on the balloon where it
does not. Reporting only opens the feedback page in the browser; nothing is
sent until the user sends it there.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtGui import QImage

from snipux import platform
from snipux.app.notices import Notices
from snipux.app.tray.artwork import load_app_icon
from snipux.feedback.opening import report_crash
from snipux.i18n import tr

_ICON_PX = 256
_REPORT = "report"


class CrashNotice:
    def __init__(
        self,
        notices: Notices,
        crash_log_path: Callable[[], Path],
        report: Callable[[Path], object] = report_crash,
    ):
        self._notices = notices
        self._crash_log_path = crash_log_path
        self._report = report

    def tell(self, message: str) -> None:
        """What `install_crash_log` calls with what went wrong."""
        label = tr("Report this crash")
        notification = platform.ActionNotification(
            tr("Snipux ran into a problem"), message, _icon(),
            ((platform.CLICKED, label), (_REPORT, label)),
        )
        plainly = tr("{problem} Click here to report it.", problem=message)
        self._notices.say_with_actions(notification, plainly, self._act)

    def _act(self, key: str) -> None:
        if key in (platform.CLICKED, _REPORT):
            self._report(self._crash_log_path())


def _icon() -> QImage:
    return load_app_icon().pixmap(_ICON_PX, _ICON_PX).toImage()
