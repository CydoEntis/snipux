"""The camera bubble, from arming a recording to its end.

`snipux.camera` is imported inside the methods that need it, never at the
top: this module is loaded with the tray, and the bubble is a window.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QPoint, QRectF, Signal

from snipux import platform, setup_desktop
from snipux.app.notices import Notices
from snipux.app.recorder.placement import screen_for
from snipux.app.screens import Screens
from snipux.config.camera import load_last_camera, save_last_camera
from snipux.i18n import tr

if TYPE_CHECKING:
    from snipux.camera import Camera, CameraBubble, CameraFeed


class CameraBubbleHost(QObject):
    """Up while a recording is armed, counting down or running, if a camera
    is chosen. A camera that cannot be started is said out loud and left
    out: the recording itself never waits for it or stops for it.

    `changed` fires when which camera, if any, is chosen changes.
    """

    changed = Signal()

    def __init__(self, screens: Screens, notices: Notices):
        super().__init__()
        self._screens = screens
        self._notices = notices
        self.bubble: CameraBubble | None = None
        self._feed: CameraFeed | None = None
        # Where the bubble was put, logical virtual-desktop. While it is
        # still there the user has not moved it, so it follows the region.
        self._placed_at: QPoint | None = None

    # -- the choice ----------------------------------------------------------

    def cameras(self) -> list[Camera]:
        from snipux import camera

        return camera.available_cameras()

    def chosen(self) -> str:
        """The chosen camera's id, or "" for none."""
        return setup_desktop.load_recording_camera()

    def label(self) -> str:
        """What the bar says about it: "Off", or which camera."""
        chosen = self.chosen()
        if not chosen:
            return tr("Off")
        from snipux import camera

        found = camera.pick(self.cameras(), chosen)
        return found.name if found is not None else tr("No camera found")

    def choose(self, camera_id: str) -> None:
        """Remembered, across recordings and restarts, like the sound."""
        setup_desktop.save_recording_camera(camera_id)
        if camera_id:
            save_last_camera(camera_id)
        self.changed.emit()

    def toggle(self) -> None:
        """Off, or back on with the camera that was last used."""
        if self.chosen():
            self.choose("")
            return
        from snipux import camera

        found = camera.pick(self.cameras(), load_last_camera())
        if found is None:
            self._notices.say(tr("No camera was found."))
            return
        self.choose(found.id)

    # -- the bubble ------------------------------------------------------------

    def show_for(self, recorded: QRectF | None) -> None:
        """Put the bubble up over `recorded` (logical virtual-desktop, or
        None for a whole screen), or take it down if no camera is chosen.
        Shown while armed, so it can be put where it should be before
        anything is filmed."""
        camera_id = self.chosen()
        if not camera_id:
            self.close()
            return
        if self.bubble is None:
            self._build()
            self._place(recorded)
            self.bubble.show()
            self.raise_()
        self._restart_feed(camera_id)

    def follow(self, recorded: QRectF) -> None:
        """The region was reframed: go with it, unless the user has already
        put the bubble somewhere of their own."""
        if self.bubble is None:
            return
        if self.bubble.pos() == self._placed_at:
            self._place(recorded)
        else:
            self.bubble.fit_to(recorded)

    def raise_(self) -> None:
        """Above the overlay and the recording's outline, which were shown
        after it and are kept on top just as it is."""
        if self.bubble is not None:
            self.bubble.raise_()

    def close(self) -> None:
        if self._feed is not None:
            self._feed.stop()
            self._feed = None
        if self.bubble is not None:
            self.bubble.close()
            self.bubble.deleteLater()
            self.bubble = None
        self._placed_at = None

    def _build(self) -> None:
        from snipux.camera import CameraBubble

        bubble = CameraBubble(
            setup_desktop.load_camera_bubble_size(),
            mirrored=setup_desktop.load_camera_mirror(),
            shape=setup_desktop.load_camera_bubble_shape(),
        )
        bubble.size_chosen.connect(self._on_size_chosen)
        bubble.shape_chosen.connect(self._on_shape_chosen)
        bubble.mirror_toggled.connect(self._on_mirror_toggled)
        bubble.turned_off.connect(self._on_turned_off)
        self.bubble = bubble

    def _place(self, recorded: QRectF | None) -> None:
        from snipux.camera import bubble_top_left

        area = recorded if recorded is not None else self._whole_screen()
        if area is None:
            return
        self.bubble.fit_to(area)
        self._placed_at = bubble_top_left(area, self.bubble.width())
        self.bubble.move(self._placed_at)

    def _whole_screen(self) -> QRectF | None:
        """The screen a full-screen recording is of: the focused one, as the
        recorder takes it, where the platform can say which."""
        focused = platform.current.active_screen_geometry()
        if focused is not None:
            return QRectF(focused)
        return screen_for(None, self._screens.geometries())

    def _restart_feed(self, camera_id: str) -> None:
        from snipux.camera import CameraFeed

        if self._feed is not None:
            self._feed.stop()
        self._feed = CameraFeed()
        self._feed.frame_arrived.connect(self.bubble.set_frame)
        self._feed.failed.connect(self._on_failed)
        self._feed.start(camera_id)

    # -- what the bubble and the camera say --------------------------------------

    def _on_failed(self, sentence: str) -> None:
        self.close()
        self._notices.say(f"{sentence} " + tr("Recording without the camera."))

    def _on_shape_chosen(self, shape: str) -> None:
        setup_desktop.save_camera_bubble_shape(shape)
        if self.bubble is not None:
            self.bubble.set_shape(shape)

    def _on_size_chosen(self, size: str) -> None:
        setup_desktop.save_camera_bubble_size(size)
        if self.bubble is not None:
            moved = self.bubble.pos() != self._placed_at
            self.bubble.set_size(size)
            # Grown about its centre. One the user had not moved still
            # counts as not moved, so it goes on following the region.
            if not moved:
                self._placed_at = self.bubble.pos()

    def _on_mirror_toggled(self, mirrored: bool) -> None:
        setup_desktop.save_camera_mirror(mirrored)
        if self.bubble is not None:
            self.bubble.set_mirrored(mirrored)

    def _on_turned_off(self) -> None:
        self.close()
        self.choose("")
