"""The Capture page: the shortcuts, and what a snip does next."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

from .. import setup_desktop
from ..design import tokens
from ..winchrome import SectionHeading
from .conflict import (
    ConflictBanner,
    history_note,
    record_note,
    refused_by,
    why_it_is_checked,
)
from .pane import Pane
from .radio import RadioGroup
from .recorder import ShortcutRecorder
from .rows import SwitchRow
from .text import note_label


_JOBS = {
    setup_desktop.SNIP: "snipping",
    setup_desktop.RECORD: "recording",
    setup_desktop.HISTORY: "the clothesline",
}


class CapturePane(Pane):
    def __init__(self, config_dir: Path | None = None):
        super().__init__(config_dir)
        self._build_shortcuts()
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

        self._lay_out()

    def _build_shortcuts(self) -> None:
        self.recorder = ShortcutRecorder(setup_desktop.load_shortcut(self._config_dir))
        self.recorder.recorded.connect(self._on_recorded)
        self._conflict = ConflictBanner()
        # A way to have none, unlike the snip shortcut: recording is
        # reachable without it.
        self.record_recorder = ShortcutRecorder(
            setup_desktop.load_record_shortcut(self._config_dir) or "", clearable=True
        )
        self.record_recorder.recorded.connect(self._on_recorded)
        self._record_conflict = ConflictBanner()
        self.history_recorder = ShortcutRecorder(
            setup_desktop.load_history_shortcut(self._config_dir) or "", clearable=True
        )
        self.history_recorder.recorded.connect(self._on_recorded)
        self._history_conflict = ConflictBanner()
        self._refresh_conflicts()

    def _lay_out(self) -> None:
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
            SectionHeading("Clothesline shortcut"),
            self.history_recorder,
            self._history_conflict,
            note_label(history_note(), tokens.Win.TEXT_FAINT),
            None,
            SectionHeading("After capture"),
            *self.after.cards.values(),
            self.instant_saves,
        )

    def _on_recorded(self, _accelerator: str) -> None:
        # Every banner: each shortcut is what the others must not be.
        self._refresh_conflicts()
        self.edited.emit()

    def _chosen(self) -> dict[setup_desktop.ShortcutAction, str]:
        return {
            setup_desktop.SNIP: self.recorder.shortcut_value(),
            setup_desktop.RECORD: self.record_recorder.shortcut_value(),
            setup_desktop.HISTORY: self.history_recorder.shortcut_value(),
        }

    def _refresh_conflicts(self) -> None:
        banners = {
            setup_desktop.SNIP: self._conflict,
            setup_desktop.RECORD: self._record_conflict,
            setup_desktop.HISTORY: self._history_conflict,
        }
        chosen = self._chosen()
        for action, banner in banners.items():
            others = [held for other, held in chosen.items() if other is not action]
            banner.show_for(chosen[action], action, *others)

    def values(self) -> dict:
        return {
            "shortcut": self.recorder.shortcut_value(),
            "record_shortcut": self.record_recorder.shortcut_value(),
            "history_shortcut": self.history_recorder.shortcut_value(),
            "after_capture": self.after.value(),
            "instant_saves": self.instant_saves.switch.isChecked(),
        }

    def refusal(self) -> tuple[str, str] | None:
        chosen = self._chosen()
        return _one_key_two_jobs(chosen) or self._held_elsewhere(chosen)

    def _held_elsewhere(
        self, chosen: dict[setup_desktop.ShortcutAction, str]
    ) -> tuple[str, str] | None:
        for action, shortcut in chosen.items():
            saved = setup_desktop.load_action_shortcut(action, self._config_dir)
            holder = refused_by(shortcut, saved)
            if holder is not None:
                return (
                    "Shortcut already in use",
                    f"{shortcut} is already used by {holder} -- Snipux cannot "
                    "register it too. Choose a different combination.",
                )
        return None


def _one_key_two_jobs(
    chosen: dict[setup_desktop.ShortcutAction, str],
) -> tuple[str, str] | None:
    """Refused on every platform, not only where the OS can tell: GNOME would
    take both and fire whichever it liked."""
    for (one, shortcut), (other, held) in combinations(chosen.items(), 2):
        if shortcut and setup_desktop.same_shortcut(shortcut, held):
            return (
                "One shortcut, two jobs",
                f"{shortcut} is set for both {_JOBS[one]} and {_JOBS[other]}. "
                "Choose a different combination for one of them, or clear one.",
            )
    return None
