"""The menus: what to export, what to do with clicks, and any other, opened
over what it is for."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QRect, Signal
from PySide6.QtWidgets import QWidget

from .. import platform, setup_desktop
from ..design import tokens
from ..flowbars import FlowMenu, MenuReopenGuard
from .closeups.adding import AddingCloseUps
from .edit import Edit
from .export import estimate_size_mb, system_ffmpeg
from .exporting import Exporting
from ..i18n import tr
from ..pro import badge_text


class PlayerMenus(QObject):
    """One open at a time."""

    def __init__(
        self,
        edit: Edit,
        exporting: Exporting,
        close_ups: AddingCloseUps,
        *,
        export_button: QWidget,
        show_in_folder: Callable[[], None],
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._edit = edit
        self._exporting = exporting
        self._close_ups = close_ups
        self._export_button = export_button
        self._show_in_folder = show_in_folder
        self.menu: FlowMenu | None = None
        # One guard for them all: it blocks only the button the pointer is
        # actually over, so clicking Export while another is open still swaps
        # them in a single press. See MenuReopenGuard.
        self._guard = MenuReopenGuard()
        exporting.busyChanged.connect(export_button.show_busy)
        exporting.folderWanted.connect(show_in_folder)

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

    def open_over(self, anchor: QWidget, rows, current: str, width: int, chosen) -> None:
        """A menu of `rows` over `anchor`, which hands `chosen` the value of
        the row picked."""
        if self._may_open(anchor):
            self._open(FlowMenu(rows, current, width, guard=self._guard), chosen, anchor)

    # -- clicks ----------------------------------------------------------

    def clicks_rows(self) -> list[tuple[str, str, str, str, str]]:
        taps = self._close_ups.taps
        clicked = "" if any(tap.place for tap in taps) else tr("Nothing was clicked")
        pressed = "" if any(tap.keys for tap in taps) else (
            tr("None were remembered. Settings → Recordings has the switch.")
        )
        return [
            ("close-up", tr("Zoom in on clicks"), tr("Closer wherever you clicked"),
             badge_text("close_ups"), clicked),
            ("clicks", tr("Show clicks"), tr("A ring round each one"), "", clicked),
            ("keys", tr("Show shortcuts"), tr("Such as Ctrl+S, as they were pressed"), "",
             pressed),
        ]

    def do_with_clicks(self, what: str) -> None:
        {
            "close-up": self._close_ups.close_up_on_clicks,
            "clicks": self._close_ups.show_clicks,
            "keys": self._close_ups.show_keys,
        }[what]()

    # -- export ----------------------------------------------------------

    def open_export(self) -> None:
        if not self._may_open(self._export_button):
            return
        menu = FlowMenu(
            self.export_rows(), "", 298, guard=self._guard, explain_disabled=False
        )
        self._open(menu, self._export_picked, self._export_button)

    def export_rows(self) -> list[tuple[str, str, str, str, str]]:
        unavailable = self._exporting.unavailable()
        written = (
            ("mp4", _mp4_label()),
            ("gif", tr("Export as GIF")),
            ("webm", tr("Export as WebM")),
            ("m4a", tr("Export audio only (.m4a)")),
            ("frame", tr("Save current frame as image")),
        )
        rows = []
        for fid, label in written:
            reason = unavailable.get(fid, "")
            megabytes = estimate_size_mb(fid, self._edit.trim.length)
            size = "" if reason or not megabytes else tr("{size} MB", size=megabytes)
            rows.append((fid, label, "", size, reason))
        return [*rows, self._other_way(), ("folder", tr("Show in Folder"), "", "", "")]

    def _other_way(self) -> tuple[str, str, str, str, str]:
        """What the button does not do: ask where to, or not ask."""
        if not setup_desktop.load_ask_where_to_export():
            return ("ask", tr("Export to…"), tr("Pick a name and a folder"), "", "")
        folder = self._edit.destination(self._exporting.format).parent
        note = tr("Into {folder}", folder=folder.name or str(folder))
        return ("quiet", tr("Export without asking"), note, "", "")

    def _export_picked(self, what: str) -> None:
        if what == "folder":
            self._show_in_folder()
        elif what in ("ask", "quiet"):
            self._exporting.run(ask=what == "ask")
        else:
            self._exporting.export_as(what)


def _mp4_label() -> str:
    """The row promises what will actually be written. With a system ffmpeg,
    or Windows' own encoder, that is H.264; otherwise it is MPEG-4 Part 2,
    which does not play in a browser and must not claim to."""
    if system_ffmpeg() is not None or platform.current.qt_encodes_h264:
        return tr("Export as MP4 (H.264)")
    return tr("Export as MP4 (MPEG-4)")
