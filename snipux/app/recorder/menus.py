"""The menus off the record rail."""

from __future__ import annotations

from typing import Callable

from snipux import design, platform
from snipux.app.recorder.bar import BarHost
from snipux.app.recorder.endings import endings
from snipux.app.recorder.ready import ReadyControls
from snipux.app.recorder.state import RecordingState
from snipux.config.recording import save_recording_delay
from snipux.i18n import tr
from snipux.platform import microphones
from snipux.rail import Menu, RailButton, menu_side
from snipux.recording import AUDIO_MIC
from snipux.recordrail import Choice, RecordRail, choice_menu


class RailMenus:
    """Each opens through the overlay's one menu host, so only one is up."""

    def __init__(self, state: RecordingState, bar: BarHost, ready: ReadyControls):
        self._state = state
        self._bar = bar
        self._ready = ready
        # The last menu built, and the button it hangs off.
        self.menu: Menu | None = None
        self._button: RailButton | None = None

    def dress(self, rail: RecordRail) -> None:
        rail.micMenuClicked.connect(self.open_microphones)
        rail.cameraMenuClicked.connect(self.open_cameras)
        rail.delayClicked.connect(self.open_delay)
        rail.destinationClicked.connect(self.open_destination)

    def open_microphones(self) -> None:
        rail = self._bar.rail
        if rail is None:
            return
        found = microphones.list_microphones()
        choices = [Choice("", tr("System default"))]
        choices += [Choice(each.id, each.name) for each in found]
        if not found:
            choices = [Choice("none", "", reason=tr("No microphone found"))]
        # None is checked while the microphone is off.
        current = self._ready.audio.microphone if self._ready.audio.has(AUDIO_MIC) else None
        self._open(rail.mic_arrow, choices, current, self._ready.choose_microphone)

    def open_cameras(self) -> None:
        """Where there are none the menu says so."""
        rail = self._bar.rail
        if rail is None:
            return
        camera = self._ready.camera
        choices = [Choice(found.id, found.name) for found in camera.cameras()]
        if not choices:
            choices = [Choice("none", "", reason=tr("No camera found"))]
        self._open(
            rail.camera_arrow, choices, camera.chosen(), self._ready.choose_camera,
            footnote=_camera_footnote(),
        )

    def open_delay(self) -> None:
        rail = self._bar.rail
        if rail is None or self._state.armed is None:
            return
        words = {
            "3s": tr("3 seconds"), "5s": tr("5 seconds"), "10s": tr("10 seconds"),
        }
        choices = [
            Choice(delay, words.get(delay) or design.tokens.delay_label(delay))
            for delay in design.tokens.DELAYS
        ]
        self._open(rail.delay, choices, self._state.armed.delay, self._choose_delay)

    def open_destination(self) -> None:
        """What Stop does with this recording."""
        rail = self._bar.rail
        if rail is None or self._state.armed is None:
            return
        choices = [Choice(identifier, label, icon) for identifier, label, icon in endings()]
        self._open(
            rail.destination_arrow, choices, self._state.armed.after, self._choose_destination
        )

    def _open(
        self,
        button: RailButton,
        choices: list[Choice],
        current: str | None,
        choose: Callable[[str], None],
        footnote: str = "",
    ) -> None:
        """A second press on the button its menu is up from closes it."""
        rail = self._bar.rail
        popups = rail.parentWidget().popups
        if self.menu is not None and popups.current is self.menu:
            popups.close()
            if self._button is button:
                return

        def pick(identifier: str) -> None:
            popups.close()
            choose(identifier)

        if self.menu is not None:
            self.menu.deleteLater()
        self.menu = choice_menu(choices, current, pick, footnote=footnote)
        self._button = button
        popups.open(self.menu, button, side=menu_side(rail.side))

    def _choose_delay(self, delay: str) -> None:
        if self._state.armed is None:
            return
        save_recording_delay(delay)
        self._state.armed = self._state.armed._replace(delay=delay)
        self._ready.sync()

    def _choose_destination(self, ending: str) -> None:
        """For this recording only, never the stored preference."""
        if self._state.armed is None:
            return
        self._state.armed = self._state.armed._replace(after=ending)
        self._ready.sync()


def _camera_footnote() -> str:
    if platform.current.places_windows():
        return ""
    # Wayland lets a program neither place its own window nor keep it on
    # top: said here, where the camera is turned on, rather than left for
    # the user to find out from a recording.
    return tr(
        "This desktop puts the camera where it likes and may cover it. Drag it into place."
    )
