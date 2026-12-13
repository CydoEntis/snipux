"""The Screenshots page."""

from __future__ import annotations

from .... import setup_desktop
from ....design import tokens
from ....i18n import tr
from ....pro import badge_text
from ... import kit
from ...page import Page
from . import choices
from .filetype import FileTypeRows


class ScreenshotsPage(Page):
    identifier = "screenshots"
    name = tr("Screenshots")
    summary = tr("What happens once you've dragged a region, and where snips are saved.")
    icon = "brackets"
    search = (
        tr("After you select a region"),
        tr("Wait before taking the snip"),
        tr("Start with your last region"),
        tr("Capture mode label"),
        tr("Add a backdrop to every new capture"),
        tr("Finish with copy, save or both"),
        tr("Shutter sound"),
        tr("Screenshot folder"),
        tr("Screenshot filename"),
        tr("Screenshot format: PNG or JPEG"),
        tr("JPEG quality"),
    )

    def build(self) -> None:
        step, finish = choices.read(
            setup_desktop.load_after_capture(self.config_dir),
            setup_desktop.load_instant_saves(self.config_dir),
            setup_desktop.load_copy_on_save(self.config_dir),
        )
        self.section(tr("Delay"), self._build_delay())
        self.section(tr("After you select a region"), self._build_steps(step),
                     self._build_finishing(finish))
        self.section(tr("Saving"), self._build_saving())
        self._show_finish_row()

    def _build_delay(self) -> kit.Card:
        options = [
            (delay, tr("Off") if delay == tokens.DELAY_DEFAULT else delay)
            for delay in tokens.DELAYS
        ]
        self.delay = kit.Segmented(
            options, setup_desktop.load_capture_delay(self.config_dir),
            tr("Wait before taking the snip"),
        )
        self.bind(self.delay, "capture_delay")
        return kit.Card(kit.SettingRow(
            tr("Wait before taking the snip"),
            tr("The countdown starts once you pick a mode or let go of an area."),
            self.delay,
        ))

    def _build_steps(self, step: str) -> kit.OptionList:
        self.step = kit.OptionList(
            [
                (choices.FINISH, tr("Finish right away"),
                 tr("No overlay, no toolbar. The snip goes straight out.")),
                (choices.ANNOTATE, tr("Annotate first"),
                 tr("The frozen frame stays up with the drawing tools on it.")),
                (choices.REVIEW, tr("Open in Edit"),
                 tr("A separate window to look it over. It annotates too.")),
            ],
            step,
            tr("After you select a region"),
        )
        self.step.changed.connect(self._choice_changed)
        return self.step

    def _build_finishing(self, finish: str) -> kit.Card:
        self.finish = kit.Segmented(
            [
                (choices.COPY, tr("Copy")),
                (choices.SAVE, tr("Save")),
                (choices.BOTH, tr("Both")),
            ],
            finish,
            tr("Finish with"),
        )
        self.finish.changed.connect(self._choice_changed)
        self.finish_row = kit.SettingRow(tr("Finish with"), "", self.finish)
        self.shutter_sound = kit.ToggleRow(
            tr("Shutter sound"),
            tr("A camera click when a snip is copied or saved."),
            setup_desktop.load_shutter_sound(self.config_dir),
        )
        self.bind(self.shutter_sound, "shutter_sound")
        return kit.Card(
            self.finish_row, self._build_last_region(), self._build_mode_badge(),
            self._build_backdrop_always(), self.shutter_sound,
        )

    def _build_backdrop_always(self) -> kit.ToggleRow:
        self.backdrop_always = kit.ToggleRow(
            tr("Add a backdrop to every new capture"),
            tr("A capture that opens in the editor starts on the backdrop you used last."),
            setup_desktop.load_backdrop_always(self.config_dir),
            badge=badge_text("backdrop"),
        )
        self.bind(self.backdrop_always, "backdrop_always")
        return self.backdrop_always

    def _build_mode_badge(self) -> kit.SettingRow:
        self.mode_badge = kit.Segmented(
            [
                ("top_left", tr("Top left")),
                ("top_centre", tr("Top")),
                ("bottom_left", tr("Bottom left")),
                ("bottom_right", tr("Bottom right")),
                ("off", tr("Off")),
            ],
            setup_desktop.load_mode_badge(self.config_dir),
            tr("Capture mode label"),
        )
        self.bind(self.mode_badge, "mode_badge")
        return kit.SettingRow(
            tr("Capture mode label"),
            tr("Where the mode is shown around your selection."),
            self.mode_badge,
        )

    def _build_last_region(self) -> kit.ToggleRow:
        self.last_region = kit.ToggleRow(
            tr("Start with your last region"),
            tr("The area from your last snip is already selected when a new one opens."),
            setup_desktop.load_reuse_last_region(self.config_dir),
        )
        self.bind(self.last_region, "reuse_last_region")
        return self.last_region

    def _build_saving(self) -> kit.SavingBlock:
        self.saving = kit.SavingBlock(
            setup_desktop.load_save_folder(self.config_dir),
            setup_desktop.load_filename_pattern(self.config_dir),
            setup_desktop.load_screenshot_format(self.config_dir),
            dialog_title=tr("Save snips to"),
        )
        self.bind_saving(self.saving, "save_folder", "filename_pattern")
        self.file_type = FileTypeRows(self, self.saving)
        return self.saving

    def _show_finish_row(self) -> None:
        step = self.step.value()
        self.finish_row.setEnabled(step != choices.REVIEW)
        self.finish_row.set_description({
            choices.FINISH: tr("Where the snip goes the moment you let go."),
            choices.ANNOTATE: self._annotate_note(),
            choices.REVIEW: tr("Edit has its own Copy and Save buttons."),
        }[step])

    def _annotate_note(self) -> str:
        if self.finish.value() == choices.BOTH:
            return tr("Enter or Save copies the snip and saves it too.")
        # Enter copies whichever button the bar shows.
        return tr("The button waiting under your cursor when you're done. Enter always copies.")

    def _choice_changed(self, _value: str) -> None:
        self._show_finish_row()
        step, finish = self.step.value(), self.finish.value()
        # Before `after_capture`, so an instant snip taken between the
        # writes cannot end the old way.
        if step == choices.FINISH and not self._save_changed(
            "instant_saves", finish != choices.COPY
        ):
            return
        if step != choices.REVIEW and not self._save_changed(
            "copy_on_save", finish == choices.BOTH
        ):
            return
        self._save_changed("after_capture", choices.after_capture(step, finish))

    def _save_changed(self, name: str, value) -> bool:
        """Write `name` if it differs from what is stored. False only when
        the write failed."""
        if value == getattr(setup_desktop, f"load_{name}")(self.config_dir):
            return True
        return self.save(name, value)
