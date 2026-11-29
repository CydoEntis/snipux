"""The Capture page: the shortcut, and what a snip does next."""

from __future__ import annotations

from pathlib import Path

from .. import setup_desktop
from ..design import tokens
from ..winchrome import SectionHeading
from .conflict import ConflictBanner, refused_by, why_it_is_checked
from .pane import Pane
from .radio import RadioGroup
from .recorder import ShortcutRecorder
from .rows import SwitchRow
from .text import note_label


class CapturePane(Pane):
    def __init__(self, config_dir: Path | None = None):
        super().__init__(config_dir)
        self.recorder = ShortcutRecorder(setup_desktop.load_shortcut(config_dir))
        self.recorder.recorded.connect(self._on_recorded)
        self._conflict = ConflictBanner()
        self._conflict.show_for(self.recorder.shortcut_value())

        self.after = RadioGroup(
            tokens.AFTER_CAPTURE, setup_desktop.load_after_capture(config_dir), self
        )
        self.after.changed.connect(self.edited)
        self.instant_saves = SwitchRow(
            "Save instead of copying",
            "Only changes Capture and finish above -- on writes the file "
            "and skips the clipboard; off copies, same as today.",
            setup_desktop.load_instant_saves(config_dir),
        )
        self.instant_saves.switch.toggled.connect(self.edited)

        # "Start on the last region" deliberately has no row here. It lived
        # in this pane first and went unnoticed until it was pointed out --
        # a preference nobody finds is a preference nobody has -- so it is
        # the Last region row of the chooser's mode menu now, and choosing
        # it is what the next snip opens on. See `Chooser.set_mode`.

        self._fill(
            SectionHeading("Shortcut"),
            self.recorder,
            self._conflict,
            note_label(why_it_is_checked(), tokens.Win.TEXT_FAINT),
            None,
            SectionHeading("After capture"),
            *self.after.cards.values(),
            self.instant_saves,
        )

    def _on_recorded(self, accelerator: str) -> None:
        self._conflict.show_for(accelerator)
        self.edited.emit()

    def values(self) -> dict:
        return {
            "shortcut": self.recorder.shortcut_value(),
            "after_capture": self.after.value(),
            "instant_saves": self.instant_saves.switch.isChecked(),
        }

    def refusal(self) -> tuple[str, str] | None:
        shortcut = self.recorder.shortcut_value()
        holder = refused_by(shortcut, self._config_dir)
        if holder is None:
            return None
        return (
            "Shortcut already in use",
            f"{shortcut} is already used by {holder} -- Snipux cannot "
            "register it too. Choose a different combination.",
        )
