"""One painter for each kind of lesson picture, by `Scene.kind`."""

from __future__ import annotations

from ...model import Scene
from .bars import RecordingScene, ReplayScene, ScrollingScene
from .base import SceneView
from .editing import EditorScene, PinScene, PlayerScene
from .marking import FinishScene, RailScene
from .settings import SettingsScene
from .snipping import ChooserScene, ModesScene, SelectScene
from .tray import TrayScene

KINDS: dict[str, type[SceneView]] = {
    "select": SelectScene,
    "chooser": ChooserScene,
    "modes": ModesScene,
    "rail": RailScene,
    "finish": FinishScene,
    "tray": TrayScene,
    "recording": RecordingScene,
    "scrolling": ScrollingScene,
    "replay": ReplayScene,
    "editor": EditorScene,
    "player": PlayerScene,
    "pin": PinScene,
    "settings": SettingsScene,
}


def view_of(scene: Scene) -> SceneView:
    return KINDS[scene.kind](scene)


__all__ = ["KINDS", "SceneView", "view_of"]
