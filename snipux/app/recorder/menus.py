"""The dropdowns on the recording bar."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRect

from snipux import design, platform
from snipux.app.recorder.audio import AudioChoice
from snipux.app.recorder.bar import BarHost
from snipux.app.recorder.camera import CameraBubbleHost
from snipux.app.recorder.state import RecordingState
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.flowbars import FlowMenu, MenuReopenGuard
from snipux.i18n import tr


class BarMenus:
    """Delay and destination are per-recording: choosing one rewrites the
    armed recording, never the stored preference -- the chooser's own rule,
    that a choice made for one snip must not quietly become the user's
    setting."""

    def __init__(
        self,
        state: RecordingState,
        bar: BarHost,
        overlay: OpenOverlay,
        audio: AudioChoice,
        camera: CameraBubbleHost,
    ):
        self._state = state
        self._bar = bar
        self._overlay = overlay
        self._audio = audio
        self._camera = camera
        # The open dropdown, held so Python does not collect a parentless
        # popup out from under the user mid-choice.
        self._menu: FlowMenu | None = None
        # One guard for them all: it blocks only the control the pointer is
        # over, so clicking Audio while Delay is open still swaps them in one
        # press.
        self._guard = MenuReopenGuard()

    def open_delay(self) -> None:
        """Editable here, not just in the chooser, because this is the stage
        where a countdown actually matters."""
        if self._bar.widget is None or self._state.armed is None:
            return
        rows = [(value, design.tokens.delay_label(value), "", "", "") for value in design.tokens.DELAYS]
        self._open(
            self._bar.widget.delay_control(), rows, self._state.armed.delay,
            design.tokens.FlowMetric.MENU_W_DELAY, self._choose_delay,
        )

    def open_destination(self) -> None:
        """What Stop does with this recording."""
        if self._bar.widget is None or self._state.armed is None:
            return
        rows = [
            (identifier, label, note, "", "")
            for identifier, _glyph, label, note in design.tokens.RECORD_DESTINATIONS
        ]
        self._open(
            self._bar.widget.destination_control(), rows, self._state.armed.after,
            FlowMenu.fitting_width(rows, design.tokens.FlowMetric.MENU_W_DEST),
            self._choose_destination,
        )

    def open_audio(self) -> None:
        """Every source is listed whatever the platform can do; the ones it
        cannot carry its reason and refuse to be chosen. Leaving them out
        would be the same lie the handoff forbids, told by omission.
        """
        if self._bar.widget is None:
            return
        rows = [
            (identifier, label, note, "",
             platform.current.audio_source_unavailable_reason(identifier))
            for identifier, _icon, label, note in design.tokens.AUDIO_SOURCES
        ]
        self._open(
            self._bar.widget.audio_control(), rows, self._audio.source,
            design.tokens.FlowMetric.MENU_W_AUDIO, self._choose_audio,
        )

    def open_camera(self) -> None:
        """No camera, or one of those there are. Where there are none the
        menu says so rather than offering only "Off"."""
        if self._bar.widget is None:
            return
        rows = [("", tr("Off"), tr("No camera in the recording"), "", "")]
        rows += [(found.id, found.name, "", "", "") for found in self._camera.cameras()]
        if len(rows) == 1:
            rows.append(("none", tr("No camera found"), "", "", tr("Connect a camera to use one")))
        width = FlowMenu.fitting_width(rows, design.tokens.FlowMetric.MENU_W_AUDIO)
        self._open(
            self._bar.widget.camera_control(), rows, self._camera.chosen(), width,
            self._choose_camera, footnote=_camera_footnote(),
        )

    def _open(
        self,
        control,
        rows: list,
        current: str,
        width: int,
        choose: Callable[[str], None],
        footnote: str = "",
    ) -> None:
        if self._guard.blocks_reopen(control):
            # The press that dismissed this menu, arriving at the
            # control underneath. See MenuReopenGuard.
            return
        menu = FlowMenu(rows, current, width, footnote=footnote, guard=self._guard)
        menu.glass.set_host(self._overlay.window)
        menu.chosen.connect(choose)
        # Clear of the region being recorded -- the one thing on screen the
        # user is trying to look at -- and on the screen even where the bar
        # sits low, as it does for a region near the bottom edge.
        menu.open_clear_of(QRect(control.mapToGlobal(control.rect().topLeft()),
                                 control.size()))
        self._menu = menu

    def _choose_delay(self, value: str) -> None:
        if self._state.armed is None:
            return
        self._state.armed = self._state.armed._replace(delay=value)
        if self._bar.widget is not None:
            self._bar.widget.set_delay(value)
            self._bar.reposition()

    def _choose_destination(self, value: str) -> None:
        if self._state.armed is None:
            return
        self._state.armed = self._state.armed._replace(after=value)
        if self._bar.widget is not None:
            self._bar.widget.set_destination(value)
            self._bar.reposition()

    def _choose_audio(self, value: str) -> None:
        self._audio.choose(value)
        if self._bar.widget is not None:
            self._bar.widget.set_audio(value)

    def _choose_camera(self, value: str) -> None:
        """Shown at once while a recording is armed, so it can be put where
        it should be before anything is filmed."""
        self._camera.choose(value)
        if self._state.armed is not None:
            self._camera.show_for(self._state.armed.rect)


def _camera_footnote() -> str:
    if platform.current.places_windows():
        return ""
    # Wayland lets a program neither place its own window nor keep it on
    # top: said here, where the camera is turned on, rather than left for
    # the user to find out from a recording.
    return tr(
        "This desktop puts the camera where it likes and may cover it. Drag it into place."
    )
