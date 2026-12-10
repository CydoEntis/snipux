"""The Capture page: the shortcuts, and what a snip does next."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

from PySide6.QtWidgets import QWidget

from .. import setup_desktop
from ..design import tokens
from ..i18n import tr
from ..winchrome import SectionHeading
from .conflict import (
    ConflictBanner,
    history_note,
    record_note,
    refused_by,
    tool_note,
    why_it_is_checked,
)
from .pane import Pane
from .radio import RadioGroup
from .recorder import ShortcutRecorder
from .rows import SwitchRow
from .text import note_label


_JOBS = {
    setup_desktop.SNIP: tr("snipping"),
    setup_desktop.RECORD: tr("recording"),
    setup_desktop.HISTORY: tr("showing recents"),
    setup_desktop.TEXT: tr("copying text"),
    setup_desktop.MEASURE: tr("measuring"),
    setup_desktop.STEPS: tr("recording steps"),
    setup_desktop.DRAW: tr("drawing on the screen"),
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
            tr("Save instead of copying"),
            tr(
                "Only changes Capture and finish above -- on writes the file "
                "and skips the clipboard; off copies, same as today."
            ),
            setup_desktop.load_instant_saves(config_dir),
        )
        self.instant_saves.switch.toggled.connect(self.edited)
        self.shutter_sound = SwitchRow(
            tr("Shutter sound"),
            tr("A camera click when a snip is copied or saved."),
            setup_desktop.load_shutter_sound(config_dir),
        )
        self.shutter_sound.switch.toggled.connect(self.edited)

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
        self.tool_recorders = {
            tool: self._tool_recorder(tool) for tool in setup_desktop.TOOLS
        }
        self._tool_conflicts = {tool: ConflictBanner() for tool in setup_desktop.TOOLS}
        self._refresh_conflicts()

    def _tool_recorder(self, tool: setup_desktop.ShortcutAction) -> ShortcutRecorder:
        recorder = ShortcutRecorder(
            setup_desktop.load_action_shortcut(tool, self._config_dir) or "", clearable=True
        )
        recorder.recorded.connect(self._on_recorded)
        return recorder

    def _tool_rows(self) -> list[QWidget | None]:
        rows = []
        for tool in setup_desktop.TOOLS:
            rows += [
                SectionHeading(tool.label[:1].upper() + tool.label[1:]),
                self.tool_recorders[tool],
                self._tool_conflicts[tool],
                note_label(tool_note(tool), tokens.Win.TEXT_FAINT),
                None,
            ]
        return rows

    def _lay_out(self) -> None:
        # "Start on the last region" deliberately has no row here. It lived
        # in this pane first and went unnoticed until it was pointed out --
        # a preference nobody finds is a preference nobody has -- so it is
        # the Last region row of the chooser's mode menu now, and choosing
        # it is what the next snip opens on. See `Chooser.set_mode`.

        self._fill(
            SectionHeading(tr("Shortcut")),
            self.recorder,
            self._conflict,
            note_label(why_it_is_checked(), tokens.Win.TEXT_FAINT),
            None,
            SectionHeading(tr("Record shortcut")),
            self.record_recorder,
            self._record_conflict,
            note_label(record_note(), tokens.Win.TEXT_FAINT),
            None,
            SectionHeading(tr("Recents shortcut")),
            self.history_recorder,
            self._history_conflict,
            note_label(history_note(), tokens.Win.TEXT_FAINT),
            None,
            *self._tool_rows(),
            SectionHeading(tr("After capture")),
            *self.after.cards.values(),
            self.instant_saves,
            self.shutter_sound,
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
            **{
                tool: recorder.shortcut_value()
                for tool, recorder in self.tool_recorders.items()
            },
        }

    def _refresh_conflicts(self) -> None:
        banners = {
            setup_desktop.SNIP: self._conflict,
            setup_desktop.RECORD: self._record_conflict,
            setup_desktop.HISTORY: self._history_conflict,
            **self._tool_conflicts,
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
            **{
                f"{tool.name}_shortcut": recorder.shortcut_value()
                for tool, recorder in self.tool_recorders.items()
            },
            "after_capture": self.after.value(),
            "instant_saves": self.instant_saves.switch.isChecked(),
            "shutter_sound": self.shutter_sound.switch.isChecked(),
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
                    tr("Shortcut already in use"),
                    tr(
                        "{shortcut} is already used by {holder} -- Snipux cannot "
                        "register it too. Choose a different combination.",
                        shortcut=shortcut, holder=holder,
                    ),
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
                tr("One shortcut, two jobs"),
                tr(
                    "{shortcut} is set for both {one} and {other}. "
                    "Choose a different combination for one of them, or clear one.",
                    shortcut=shortcut, one=_JOBS[one], other=_JOBS[other],
                ),
            )
    return None
