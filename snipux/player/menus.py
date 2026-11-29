"""The two menus: how fast to play, and what to export as."""

from __future__ import annotations

from PyQt6.QtCore import QObject, QRect, pyqtSignal
from PyQt6.QtWidgets import QWidget

from .. import platform
from ..design import tokens
from ..flowbars import FlowMenu, MenuReopenGuard
from .edit import Edit
from .export import estimate_size_mb, system_ffmpeg
from .exporting import Exporting
from .playback import Playback


class PlayerMenus(QObject):
    """One open at a time."""

    formatChosen = pyqtSignal()

    def __init__(
        self,
        edit: Edit,
        playback: Playback,
        exporting: Exporting,
        *,
        speed_button: QWidget,
        export_button: QWidget,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._edit = edit
        self._playback = playback
        self._exporting = exporting
        self._speed_button = speed_button
        self._export_button = export_button
        self.menu: FlowMenu | None = None
        # One guard for both: it blocks only the button the pointer is
        # actually over, so clicking Export while Speed is open still swaps
        # them in a single press. See MenuReopenGuard.
        self._guard = MenuReopenGuard()

    def is_open(self) -> bool:
        return self.menu is not None

    def close(self) -> None:
        if self.menu is not None:
            self.menu.close()
            self.menu = None

    def _may_open(self, anchor: QWidget) -> bool:
        self.close()
        # Blocked, it is the press that closed this menu, arriving at the
        # button underneath -- not a new click. See MenuReopenGuard.
        return not self._guard.blocks_reopen(anchor)

    def _open(self, menu: FlowMenu, chosen, anchor: QWidget) -> None:
        self.menu = menu
        menu.chosen.connect(chosen)
        menu.open_above(
            QRect(anchor.mapToGlobal(anchor.rect().topLeft()), anchor.size())
        )

    def open_speed(self) -> None:
        if not self._may_open(self._speed_button):
            return
        rows = [(value, f"{value}×", "", "", "") for value in tokens.SPEEDS]
        menu = FlowMenu(rows, self._playback.speed, 110, guard=self._guard)
        self._open(menu, self._playback.set_speed, self._speed_button)

    def open_export(self) -> None:
        if not self._may_open(self._export_button):
            return
        menu = FlowMenu(
            self._export_rows(), self._exporting.format, 298,
            footnote=tokens.EXPORT_FOOTNOTE, guard=self._guard,
        )
        self._open(menu, self.choose_format, self._export_button)

    def _export_rows(self) -> list[tuple[str, str, str, str, str]]:
        unavailable = self._exporting.unavailable()
        rows = []
        for fid, _glyph, label, note, _rate in tokens.EXPORT_FORMATS:
            reason = unavailable.get(fid, "")
            size = "" if reason else f"{estimate_size_mb(fid, self._edit.trim.kept)} MB"
            if fid == "mp4":
                label, note = _mp4_row(note)
            rows.append((fid, label, note, size, reason))
        return rows

    def choose_format(self, format_id: str) -> None:
        self._exporting.format = format_id
        self.formatChosen.emit()


def _mp4_row(note: str) -> tuple[str, str]:
    """The row promises what will actually be written. With a system ffmpeg,
    or Windows' own encoder, that is H.264, which is the handoff's own
    wording; otherwise it is MPEG-4 Part 2, which does not play in a browser
    and must not claim to."""
    if system_ffmpeg() is not None or platform.current.qt_encodes_h264:
        return "MP4 (H.264)", note
    return "MP4 (MPEG-4)", "Desktop players only."
