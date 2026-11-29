"""The Capture page: the two shortcuts, and what a snip does next."""

from __future__ import annotations

from pathlib import Path

from .. import setup_desktop
from ..design import tokens
from ..winchrome import SectionHeading
from .conflict import ConflictBanner, record_note, refused_by, why_it_is_checked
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
        # A way to have none, unlike the snip shortcut: recording is
        # reachable without it.
        self.record_recorder = ShortcutRecorder(
            setup_desktop.load_record_shortcut(config_dir) or "", clearable=True
        )
        self.record_recorder.recorded.connect(self._on_recorded)
        self._record_conflict = ConflictBanner()
        self._refresh_conflicts()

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
            SectionHeading("Record shortcut"),
            self.record_recorder,
            self._record_conflict,
            note_label(record_note(), tokens.Win.TEXT_FAINT),
            None,
            SectionHeading("After capture"),
            *self.after.cards.values(),
            self.instant_saves,
        )

    def _on_recorded(self, _accelerator: str) -> None:
        # Both banners: each shortcut is what the other must not be.
        self._refresh_conflicts()
        self.edited.emit()

    def _refresh_conflicts(self) -> None:
        snip = self.recorder.shortcut_value()
        record = self.record_recorder.shortcut_value()
        self._conflict.show_for(snip, setup_desktop.SNIP, record)
        self._record_conflict.show_for(record, setup_desktop.RECORD, snip)

    def values(self) -> dict:
        return {
            "shortcut": self.recorder.shortcut_value(),
            "record_shortcut": self.record_recorder.shortcut_value(),
            "after_capture": self.after.value(),
            "instant_saves": self.instant_saves.switch.isChecked(),
        }

    def refusal(self) -> tuple[str, str] | None:
        snip = self.recorder.shortcut_value()
        record = self.record_recorder.shortcut_value()
        if setup_desktop.same_shortcut(snip, record):
            # Refused on every platform, not only where the OS can tell:
            # GNOME would take both and fire whichever it liked.
            return (
                "One shortcut, two jobs",
                f"{snip} is set for both snipping and recording. Choose a "
                "different combination for one of them, or clear the record "
                "shortcut.",
            )
        for shortcut, saved in (
            (record, setup_desktop.load_record_shortcut(self._config_dir)),
            (snip, setup_desktop.load_shortcut(self._config_dir)),
        ):
            holder = refused_by(shortcut, saved)
            if holder is not None:
                return (
                    "Shortcut already in use",
                    f"{shortcut} is already used by {holder} -- Snipux cannot "
                    "register it too. Choose a different combination.",
                )
        return None
