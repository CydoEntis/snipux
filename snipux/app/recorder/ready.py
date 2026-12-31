"""What the record rail shows, and what its buttons do."""

from __future__ import annotations

from snipux import platform, setup_desktop
from snipux.app.recorder.audio import AudioChoice
from snipux.app.recorder.bar import BarHost
from snipux.app.recorder.camera import CameraBubbleHost
from snipux.app.recorder.endings import ending_label
from snipux.app.recorder.state import RecordingState
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.i18n import tr
from snipux.platform import microphones
from snipux.recording import AUDIO_MIC, AUDIO_SYSTEM
from snipux.recordrail import RecordRail


class ReadyControls:
    """Sound, camera and mouse are remembered; delay is too, and the ending
    is for this recording alone."""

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
        self.audio = audio
        self.camera = camera
        camera.changed.connect(self.sync)

    def dress(self, rail: RecordRail) -> None:
        """A rail that has just been built: fill it in and answer it."""
        self.audio.drop_if_unavailable()
        rail.micToggled.connect(self.toggle_mic)
        rail.systemClicked.connect(self.toggle_system)
        rail.cameraToggled.connect(self.toggle_camera)
        rail.mouseClicked.connect(self.toggle_mouse)
        self.sync()

    def sync(self) -> None:
        rail = self._bar.rail
        if rail is None or rail.state() != RecordRail.READY:
            return
        self._show_sound(rail)
        chosen = self.camera.chosen()
        rail.set_camera(
            bool(chosen),
            tr("Camera: {camera}", camera=self.camera.label()) if chosen else tr("Webcam off"),
        )
        system = platform.current
        rail.set_mouse(
            setup_desktop.load_recording_draw_cursor(),
            "" if system.records_cursor() else system.cursor_toggle_unavailable_reason(),
        )
        if self._state.armed is not None:
            rail.set_delay(self._state.armed.delay)
            rail.set_destination(ending_label(self._state.armed.after))
        self._bar.reposition()

    def toggle_mic(self) -> None:
        self.audio.toggle(AUDIO_MIC)
        self.sync()

    def toggle_system(self) -> None:
        self.audio.toggle(AUDIO_SYSTEM)
        self.sync()

    def choose_microphone(self, device_id: str) -> None:
        self.audio.choose_microphone(device_id)
        self.sync()

    def drop_microphone(self) -> None:
        if self.audio.has(AUDIO_MIC):
            self.toggle_mic()

    def toggle_camera(self) -> None:
        self.camera.toggle()
        self._show_bubble()

    def choose_camera(self, camera_id: str) -> None:
        """Shown at once, so it can be put where it should be before
        anything is filmed."""
        self.camera.choose(camera_id)
        self._show_bubble()

    def toggle_mouse(self) -> None:
        on = not setup_desktop.load_recording_draw_cursor()
        setup_desktop.save_recording_draw_cursor(on)
        window = self._overlay.window
        if window is not None:
            window.chooser.set_record_cursor(on)
            # It is kept for every recording to come, so it is said.
            window.notices.say("select", tr("The mouse will be recorded") if on else tr(
                "The mouse will not be recorded until you turn it back on"
            ))
        self.sync()

    def _show_bubble(self) -> None:
        if self._state.armed is not None:
            self.camera.show_for(self._state.armed.rect)

    def _show_sound(self, rail: RecordRail) -> None:
        mic_on = self.audio.has(AUDIO_MIC)
        rail.set_mic(
            mic_on,
            tr("Microphone: {name}", name=self._microphone_name()) if mic_on else tr("Mic off"),
            platform.current.audio_source_unavailable_reason(AUDIO_MIC),
        )
        rail.set_system(
            self.audio.has(AUDIO_SYSTEM),
            platform.current.audio_source_unavailable_reason(AUDIO_SYSTEM),
        )

    def _microphone_name(self) -> str:
        chosen = self.audio.microphone
        if chosen:
            for each in microphones.list_microphones():
                if each.id == chosen:
                    return each.name
        return tr("System default")
