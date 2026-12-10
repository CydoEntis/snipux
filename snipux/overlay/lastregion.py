"""Last region: the rectangle the last snip was taken from, offered back.

The stored rectangle is absolute logical, and so is everything asked of it.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF

from snipux import design, setup_desktop
from snipux.overlay.part import OverlayPart


class LastRegion(OverlayPart):
    def preselect(self) -> None:
        """Open on the last region, when the preference asks for it.

        A *pre*-selection: `set_selection`, never a commit. Committing is the
        moment `instant` finishes the snip and the moment a recording arms, and
        neither should happen because an overlay opened. What the user gets is
        the rectangle framed with the opening tool armed; nothing is captured
        until they say so.
        """
        window = self.window
        # Read off the chooser, not straight from config: it is seeded from
        # the same value, and it opens on Last region only when there is a
        # rectangle here to restore.
        if not window.chooser.reuse_last_region:
            return
        usable, _reason = self.usable()
        if usable is None:
            return
        # No drag, so no anchor -- the recalled rectangle's own monitor is
        # what `placement.bounds` should resolve against, exactly as for
        # Window and Full screen above.
        window.selection.anchor = None
        # `usable` is absolute; `selection.rect` is window-local.
        window.set_selection(window.desk.to_local_rect(usable).toRect())
        # Set *after* `set_selection`, which clears it: this is the one
        # caller for which the flag must survive.
        window.selection.recalled = True
        window.selection.opened_on_region = True
        window.bar_host.sync()
        window.hiding.start()

    def usable(self) -> tuple[QRectF | None, str]:
        """The stored region as it lands on this frame, absolute -- or None and
        the chooser's reason why not.

        The desk may have changed since. Clipped to the frame, the only source
        of pixels there is; and it must still touch a real monitor, because the
        frame's span is the union of them and a staggered desk leaves gaps inside
        it that no display shows. Where each screen has a window of its own, that
        drops a rectangle remembered on any other screen.
        """
        stored = setup_desktop.load_last_region()
        if stored is None:
            return None, design.tokens.LAST_REGION_NONE
        usable = QRectF(*stored).intersected(
            self.window.desk.span
        )
        if usable.isEmpty() or not any(
            usable.intersects(geometry) for geometry in self.window.desk.monitors
        ):
            return None, design.tokens.LAST_REGION_OFF_DESK
        return usable, ""

    def seed(self) -> None:
        """Tell the chooser what Last region would restore on this frame."""
        usable, reason = self.usable()
        self.window.chooser.set_last_region(None if usable is None else usable.size(), reason)

    def select(self) -> None:
        """Last region chosen. A commit, unlike `preselect`: choosing the mode is
        the user choosing that rectangle, where that is the overlay offering it.
        """
        window = self.window
        window.selection.anchor = None
        usable, _reason = self.usable()
        if usable is None:
            return
        window.commit_selection(window.desk.to_local_rect(usable).toRect())

    def remember(self) -> None:
        """Write down the rectangle a snip came from -- once a capture has really
        happened. One dragged, reconsidered and abandoned is not what anyone
        means by "the last region".
        """
        window = self.window
        if window.selection.rect is None:
            return
        absolute = window.desk.to_absolute_rect(QRectF(window.selection.rect)).toRect()
        if absolute.width() <= 0 or absolute.height() <= 0:
            return
        setup_desktop.save_last_region(
            (absolute.x(), absolute.y(), absolute.width(), absolute.height())
        )
