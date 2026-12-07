"""The Saving page: where snips and recordings go, and how a recording is made."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QGridLayout, QWidget

from .. import platform, setup_desktop
from ..design import tokens
from ..i18n import tr
from ..winchrome import SecondaryButton, SectionHeading, ui_font
from .camera import CameraRows
from .destination import Destination
from .pane import Pane
from .radio import RadioGroup
from .rows import ControlRow, SpinRow, SwitchRow
from .select import Select

_CHIPS_ACROSS = 4


class SavingPane(Pane):
    def __init__(self, config_dir: Path | None = None):
        super().__init__(config_dir)
        self.snips = Destination(
            setup_desktop.load_save_folder(config_dir),
            setup_desktop.load_filename_pattern(config_dir),
            folder_name=tr("Folder"),
            pattern_name=tr("Filename"),
            dialog_title=tr("Save snips to"),
            extension="png",
            parent=self,
        )
        # "mp4" is a promise about a video's name, and on GNOME even the
        # extension is not this app's to choose (Shell picks the container),
        # so it is illustrative of the pattern, not of the container.
        self.recordings = Destination(
            setup_desktop.load_recording_folder(config_dir),
            setup_desktop.load_recording_filename_pattern(config_dir),
            folder_name=tr("Recordings folder"),
            pattern_name=tr("Recording filename"),
            dialog_title=tr("Save recordings to"),
            extension="mp4",
            parent=self,
        )
        self.recording_after = RadioGroup(
            tokens.RECORDING_AFTER, setup_desktop.load_recording_after(config_dir), self
        )
        self.frame_rate = SpinRow(
            tr("Recording frame rate"),
            tr(
                "GNOME recordings ask for this many frames per second. Windows "
                "measures its own rate instead and ignores this."
            ),
            setup_desktop.load_recording_frame_rate(config_dir),
        )
        self.draw_cursor = self._build_draw_cursor()
        self.clicks, self.keys = self._build_input_rows()
        self._build_ring_choices()
        self.camera = CameraRows(config_dir)
        self.camera.connect_edited(self.edited)
        self.snips.edited.connect(self.edited)
        self.recordings.edited.connect(self.edited)
        self.recording_after.changed.connect(self.edited)
        self.frame_rate.spin.valueChanged.connect(self.edited)
        self.draw_cursor.switch.toggled.connect(self.edited)
        self.clicks.switch.toggled.connect(self.edited)
        self.keys.switch.toggled.connect(self.edited)
        self._lay_out()

    def _build_draw_cursor(self) -> SwitchRow:
        # The same flag the chooser row carries, reading and writing the
        # same stored value -- so the two can never disagree. Greyed here
        # where the platform cannot honour it, rather than left as a switch
        # that moves and changes nothing, which is what this was on Windows.
        records_cursor = platform.current.records_cursor()
        row = SwitchRow(
            tr("Show the cursor in recordings"),
            tr("Composites the mouse pointer into the video.")
            if records_cursor
            else platform.current.cursor_toggle_unavailable_reason(),
            setup_desktop.load_recording_draw_cursor(self._config_dir),
        )
        row.switch.setEnabled(records_cursor)
        return row

    def _build_input_rows(self) -> tuple[SwitchRow, SwitchRow]:
        why_not = platform.current.input_watch_unavailable_reason()
        rows = (
            SwitchRow(
                tr("Remember clicks while recording"),
                why_not or tr(
                    "For Zoom in on clicks in the editor. Kept until Snipux "
                    "closes, and never in a file."
                ),
                setup_desktop.load_recording_clicks(self._config_dir),
            ),
            SwitchRow(
                tr("Remember shortcuts while recording"),
                why_not or tr("Such as Ctrl+S, to show in the video. Never what you type."),
                setup_desktop.load_recording_keys(self._config_dir),
            ),
        )
        for row in rows:
            row.switch.setEnabled(not why_not)
        return rows

    def _build_ring_choices(self) -> None:
        colours = setup_desktop.click_ring_colours()
        self.ring_colour = Select(
            [(value, name, None) for value, name in colours],
            setup_desktop.load_click_ring_colour(self._config_dir),
        )
        self.ring_size = Select(
            [(size, label, None) for size, label, _scale in tokens.CLICK_RING_SIZES],
            setup_desktop.load_click_ring_size(self._config_dir),
        )
        self.ring_colour.changed.connect(self.edited)
        self.ring_size.changed.connect(self.edited)

    def _build_chips(self) -> QWidget:
        # A grid, not a row: eight chips in one line are wider than the pane,
        # and a pane that scrolls sideways puts the controls beside them --
        # Choose..., the switch -- off the edge of the window.
        widget = QWidget()
        chips = QGridLayout(widget)
        chips.setSpacing(6)
        chips.setContentsMargins(0, 0, 0, 0)
        snips = self.snips
        for index, (token, label) in enumerate(tokens.FILENAME_TOKENS):
            chip = SecondaryButton(f"{token}  {label}")
            chip.setFixedHeight(26)
            chip.setFont(ui_font(11, 500))
            chip.clicked.connect(lambda _c, t=token: snips.append(t))
            chips.addWidget(chip, index // _CHIPS_ACROSS, index % _CHIPS_ACROSS)
        return widget

    def _lay_out(self) -> None:
        self._fill(
            SectionHeading(tr("Folder")),
            self.snips.folder_row,
            None,
            SectionHeading(tr("Filename")),
            self.snips.filename,
            self.snips.preview,
            self._build_chips(),
            None,
            SectionHeading(tr("Recording")),
            self.frame_rate,
            self.draw_cursor,
            self.clicks,
            ControlRow(
                tr("Click ring colour"), tr("For rings added in the editor."), self.ring_colour
            ),
            ControlRow(tr("Click ring size"), "", self.ring_size),
            self.keys,
            *self.camera.rows(),
            None,
            SectionHeading(tr("When a recording finishes")),
            *self.recording_after.cards.values(),
            None,
            SectionHeading(tr("Recordings folder")),
            self.recordings.folder_row,
            self.recordings.filename,
            self.recordings.preview,
        )

    def values(self) -> dict:
        return {
            "save_folder": self.snips.folder.text(),
            "filename_pattern": self.snips.filename.text(),
            "recording_frame_rate": self.frame_rate.spin.value(),
            "recording_draw_cursor": self.draw_cursor.switch.isChecked(),
            "click_ring_colour": self.ring_colour.value(),
            "click_ring_size": self.ring_size.value(),
            "recording_clicks": self.clicks.switch.isChecked(),
            "recording_keys": self.keys.switch.isChecked(),
            **self.camera.values(),
            "recording_after": self.recording_after.value(),
            "recording_folder": self.recordings.folder.text(),
            "recording_filename_pattern": self.recordings.filename.text(),
        }
