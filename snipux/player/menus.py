"""The menus: how fast to play, what to do with clicks, and what to export
as -- and any other, opened over what it is for."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRect, Signal
from PySide6.QtWidgets import QWidget

from .. import platform
from ..design import tokens
from ..flowbars import FlowMenu, MenuReopenGuard
from .closeups.adding import AddingCloseUps
from .edit import Edit
from .export import estimate_size_mb, system_ffmpeg
from .exporting import Exporting
from .playback import Playback
from ..i18n import tr


class PlayerMenus(QObject):
    """One open at a time."""

    formatChosen = Signal()

    def __init__(
        self,
        edit: Edit,
        playback: Playback,
        exporting: Exporting,
        close_ups: AddingCloseUps,
        *,
        clicks_button: QWidget,
        speed_button: QWidget,
        export_button: QWidget,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._edit = edit
        self._playback = playback
        self._exporting = exporting
        self._close_ups = close_ups
        self._clicks_button = clicks_button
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

    def _open(self, menu: FlowMenu, chosen, anchor: QWidget, rect: QRect | None = None) -> None:
        """Over `rect` of `anchor`, in its own logical pixels: all of it
        where there is none."""
        rect = anchor.rect() if rect is None else rect
        self.menu = menu
        menu.chosen.connect(chosen)
        menu.open_above(QRect(anchor.mapToGlobal(rect.topLeft()), rect.size()))

    def open_speed(self) -> None:
        if not self._may_open(self._speed_button):
            return
        rows = [(value, f"{value}×", "", "", "") for value in tokens.SPEEDS]
        menu = FlowMenu(rows, self._playback.speed, 110, guard=self._guard)
        self._open(menu, self._playback.set_speed, self._speed_button)

    def open_over(self, anchor: QWidget, rows, current: str, width: int, chosen, *,
                  rect: QRect | None = None) -> None:
        """A menu of `rows` over `rect` of `anchor` (all of it where there is
        none), which hands `chosen` the value of the row picked."""
        if self._may_open(anchor):
            self._open(FlowMenu(rows, current, width, guard=self._guard), chosen, anchor, rect)

    def open_clicks(self) -> None:
        if not self._may_open(self._clicks_button):
            return
        menu = FlowMenu(self._clicks_rows(), "", 298, guard=self._guard)
        self._open(menu, self._do_with_clicks, self._clicks_button)

    def _clicks_rows(self) -> list[tuple[str, str, str, str, str]]:
        taps = self._close_ups.taps
        clicked = "" if any(tap.place for tap in taps) else tr("Nothing was clicked")
        pressed = "" if any(tap.keys for tap in taps) else (
            tr("None were remembered. Settings → Recordings has the switch.")
        )
        return [
            ("close-up", tr("Zoom in on clicks"), tr("Closer wherever you clicked"), "", clicked),
            ("clicks", tr("Show clicks"), tr("A ring round each one"), "", clicked),
            ("keys", tr("Show shortcuts"), tr("Such as Ctrl+S, as they were pressed"), "",
             pressed),
        ]

    def _do_with_clicks(self, what: str) -> None:
        {
            "close-up": self._close_ups.close_up_on_clicks,
            "clicks": self._close_ups.show_clicks,
            "keys": self._close_ups.show_keys,
        }[what]()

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
            megabytes = estimate_size_mb(fid, self._edit.trim.length)
            size = "" if reason else tr("{size} MB", size=megabytes)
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
    return "MP4 (MPEG-4)", tr("Desktop players only.")
