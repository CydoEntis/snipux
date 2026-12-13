"""What goes into a recording: its frame rate, the pointer, and input."""

from __future__ import annotations

from .... import platform, setup_desktop
from ....i18n import tr
from ....recording.frame_rate import MATCH_MONITOR
from ... import kit
from .recorder import CHECKING, RecorderRow, frame_rate_words, state_of

_FRAME_RATES = (24, 30, 60)


class CaptureGroup:
    def __init__(self, page):
        self._config_dir = page.config_dir
        self.frame_rate = self._build_frame_rate()
        self.frame_rate_row = kit.SettingRow(tr("Frame rate"), "", self.frame_rate)
        self.cursor = self._build_cursor()
        self.recorder = self._build_recorder()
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
        rows = [self.frame_rate_row, self.cursor, self.clicks, self.keys]
        if self.recorder is not None:
            rows.insert(0, self.recorder.row)
        page.section(tr("Capture"), kit.Card(*rows))

    def _build_frame_rate(self) -> kit.Segmented:
        # A rate set by hand, or by an older version, gets a segment of its
        # own rather than being shown as one it is not.
        stored = setup_desktop.load_recording_frame_rate(self._config_dir)
        rates = [*sorted({*_FRAME_RATES, stored} - {MATCH_MONITOR}), MATCH_MONITOR]
        return kit.Segmented(
            [(rate, frame_rate_label(rate)) for rate in rates], stored, tr("Frame rate")
        )

    def _build_cursor(self) -> kit.ToggleRow:
        row = kit.ToggleRow(
            tr("Show the cursor"), "",
            setup_desktop.load_recording_draw_cursor(self._config_dir),
        )
        self._show_cursor_choice(row)
        return row

    def _build_recorder(self) -> RecorderRow | None:
        """Windows only: which of its two recorders will record."""
        if not platform.is_windows():
            self.frame_rate_row.set_description(_frame_rate_note(""))
            return None
        from ....recording.windows.fast import probe

        recorder = RecorderRow(probe, self._recorder_known)
        state, _vendor = state_of(probe.result())
        self.frame_rate_row.set_description(_frame_rate_note(state))
        return recorder

    def _recorder_known(self, state: str) -> None:
        self.frame_rate_row.set_description(_frame_rate_note(state))
        self._show_cursor_choice(self.cursor)

    @staticmethod
    def _show_cursor_choice(row: kit.ToggleRow) -> None:
        records_cursor = platform.current.records_cursor()
        row.set_description(
            tr("Draws the mouse pointer into the video.")
            if records_cursor
            else platform.current.cursor_toggle_unavailable_reason()
        )
        row.setEnabled(records_cursor)


def frame_rate_label(rate: int) -> str:
    return tr("Match the monitor") if rate == MATCH_MONITOR else str(rate)


def _frame_rate_note(state: str) -> str:
    note = tr("Higher is smoother and makes bigger files.")
    extra = "" if state == CHECKING else frame_rate_words(state)
    return f"{note} {extra}" if extra else note


def _input_row(name: str, note: str, why_not: str, on: bool) -> kit.ToggleRow:
    """`why_not` is only given where input cannot be seen, which is Wayland."""
    row = kit.ToggleRow(name, why_not or note, on, badge="Wayland" if why_not else "")
    row.setEnabled(not why_not)
    return row
