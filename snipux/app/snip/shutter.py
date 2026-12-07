"""The camera sound a finished snip can make."""

from __future__ import annotations

from PySide6.QtCore import QUrl

from snipux import design, setup_desktop

SOUND_PATH = design.PACKAGE_DIR / "design" / "sounds" / "shutter.wav"


class Shutter:
    def __init__(self):
        self._effect = None

    def play(self) -> None:
        """Nothing unless turned on, read fresh so the switch in Settings
        takes effect on the next snip."""
        if not setup_desktop.load_shutter_sound():
            return
        if self._effect is None:
            self._effect = _load_effect()
        self._effect.play()


def _load_effect():
    # Imported on the first sound: most people never turn it on, and nothing
    # before the tray is up needs QtMultimedia.
    from PySide6.QtMultimedia import QSoundEffect

    effect = QSoundEffect()
    effect.setSource(QUrl.fromLocalFile(str(SOUND_PATH)))
    return effect
