"""What goes into a recording: its frame rate, the pointer, and input."""

from __future__ import annotations

from .... import platform, setup_desktop
from ....i18n import tr
from ... import kit

_FRAME_RATES = (24, 30, 60)


class CaptureGroup:
    def __init__(self, page):
        self._config_dir = page.config_dir
        self.frame_rate = self._build_frame_rate()
        self.cursor = self._build_cursor()
        why_not = platform.current.input_watch_unavailable_reason()
        self.clicks = _input_row(
            tr("Record clicks"),
            tr("For Zoom in on clicks in the editor. Kept until Snipux closes, "
               "and never in a file."),
            tr("Wayland doesn't let Snipux see clicks inside other apps.") if why_not else "",
            setup_desktop.load_recording_clicks(self._config_dir),
        )
        self.keys = _input_row(
            tr("Record keys pressed"),
            tr("Such as Ctrl+S, to show in the video. Never what you type."),
            tr("Wayland doesn't let Snipux see keys pressed in other apps.") if why_not else "",
            setup_desktop.load_recording_keys(self._config_dir),
        )
        page.bind(self.frame_rate, "recording_frame_rate")
        page.bind(self.cursor, "recording_draw_cursor")
        page.bind(self.clicks, "recording_clicks")
        page.bind(self.keys, "recording_keys")
        page.section(tr("Capture"), kit.Card(
            kit.SettingRow(tr("Frame rate"), _frame_rate_note(), self.frame_rate),
            self.cursor,
            self.clicks,
            self.keys,
        ))

    def _build_frame_rate(self) -> kit.Segmented:
        # A rate set by hand, or by an older version, gets a segment of its
        # own rather than being shown as one it is not.
        stored = setup_desktop.load_recording_frame_rate(self._config_dir)
        rates = sorted({*_FRAME_RATES, stored})
        return kit.Segmented(
            [(rate, str(rate)) for rate in rates], stored, tr("Frame rate")
        )

    def _build_cursor(self) -> kit.ToggleRow:
        records_cursor = platform.current.records_cursor()
        row = kit.ToggleRow(
            tr("Show the cursor"),
            tr("Draws the mouse pointer into the video.")
            if records_cursor
            else platform.current.cursor_toggle_unavailable_reason(),
            setup_desktop.load_recording_draw_cursor(self._config_dir),
        )
        row.setEnabled(records_cursor)
        return row


def _frame_rate_note() -> str:
    note = tr("Higher is smoother and makes bigger files.")
    if platform.is_windows():
        note += " " + tr("Windows measures its own rate instead and ignores this.")
    return note


def _input_row(name: str, note: str, why_not: str, on: bool) -> kit.ToggleRow:
    """`why_not` is only given where input cannot be seen, which is Wayland."""
    row = kit.ToggleRow(name, why_not or note, on, badge="Wayland" if why_not else "")
    row.setEnabled(not why_not)
    return row
