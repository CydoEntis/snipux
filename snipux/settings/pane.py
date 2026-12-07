"""What every page of Settings is."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .. import setup_desktop
from ..design import tokens
from ..i18n import tr


class Pane(QWidget):
    """A page: padded, top-aligned, scrollable by its window.

    It reads its settings as it is built and reports `edited` when one of its
    controls is changed by hand. Nothing is written until its window says so,
    through `write`.
    """

    edited = Signal()

    def __init__(self, config_dir: Path | None):
        super().__init__()
        self._config_dir = config_dir

    def values(self) -> dict:
        """What the controls say, under the names `setup_desktop` saves each
        one by."""
        return {}

    def refusal(self) -> tuple[str, str] | None:
        """Why this page cannot be saved as it stands -- a title and what to
        say -- or None."""
        return None

    def write(self, name: str, value, before) -> str:
        """Save one of `values`, which was `before` when last known to match
        the disk. Why it could not be, or "" when it was.

        Every save_* returns False rather than raising when the write fails
        -- a read-only config directory, a full disk.
        """
        saved = getattr(setup_desktop, f"save_{name}")(value, self._config_dir)
        return "" if saved else self.cannot_write()

    def write_files(self) -> str:
        """Save what is kept as a file rather than a value. Why it could not
        be, or ""."""
        return ""

    def cannot_write(self) -> str:
        return tr(
            "Snipux could not write to {path}.\n\n"
            "Check the folder still exists and is writable, then try again.",
            path=setup_desktop.config_path(self._config_dir),
        )

    def _fill(self, *widgets: QWidget | None) -> None:
        """Lay `widgets` out down the page, a wider gap wherever one is None."""
        metric = tokens.WinMetric
        column = QVBoxLayout(self)
        column.setContentsMargins(
            metric.PANE_PAD[1], metric.PANE_PAD[0], metric.PANE_PAD[1], metric.PANE_PAD[0]
        )
        column.setSpacing(metric.FIELD_GAP)
        for widget in widgets:
            if widget is None:
                column.addSpacing(metric.GROUP_GAP - metric.FIELD_GAP)
            else:
                column.addWidget(widget)
        column.addStretch()
