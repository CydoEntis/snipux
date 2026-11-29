"""One snip over several windows: a window per screen, acting as one session.

A Wayland client cannot span two outputs with one surface, and one window
has one devicePixelRatio, so screens that differ in scale need one each too
(see `opening.open_overlay`). Every window stays on its own screen for the
whole session and only one of them is active; crossing to another screen
hands the uncommitted state over to the window already there.
"""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QRectF

from snipux.capture import Frame
from snipux.overlay.monitors import MonitorGone, screen_for_geometry
from snipux.overlay.window import OverlayWindow


class OverlayGroup:
    """The windows of one session, and which of them is active."""

    def __init__(
        self,
        *,
        on_dismissed: Callable[[], None] | None,
        on_recording_reselect: Callable[[], None] | None,
        on_active_changed: Callable[[OverlayWindow], None] | None,
    ):
        self._on_dismissed = on_dismissed
        self._on_recording_reselect = on_recording_reselect
        self._on_active_changed = on_active_changed
        self._members: list[OverlayWindow] = []
        self._active: OverlayWindow | None = None
        self._closing = False

    def add(self, frame: Frame, geometry: QRectF, **arguments) -> None:
        """Build the window over `geometry`, cut from the one frozen frame."""
        self._members.append(
            OverlayWindow(
                frame.crop(geometry),
                **arguments,
                on_dismissed=self._dismiss,
                interaction_gate=self._may_interact,
                session_key_target=self._key_target,
                on_session_hide=self._hide_others,
                on_session_restore=self._restore,
            )
        )

    def show(self, primary: QRectF) -> OverlayWindow:
        """Show every window, starting on the one over `primary`."""
        overlay = next(member for member in self._members if _span(member) == primary)
        self._active = overlay
        for member in self._members:
            member.set_session_active(member is overlay)
        # Map the initially active surface last so it receives keyboard
        # focus. Every surface stays mapped to the same QScreen for the
        # whole session.
        for member in self._members:
            if member is not overlay:
                member.show_on_screen(screen_for_geometry(_span(member)))
        overlay.show_on_screen(screen_for_geometry(primary))
        return overlay

    def _key_target(self) -> OverlayWindow | None:
        return self._active

    def _may_interact(
        self, candidate: OverlayWindow, replace_selection: bool = False
    ) -> bool:
        active = self._active
        if candidate is active:
            return True
        if active is not None and not self._gives_way(active, replace_selection):
            return False
        if active is not None:
            candidate.adopt_preselection_state(active)
            active.set_selection(None)
            active.set_session_active(False)
        self._active = candidate
        candidate.set_session_active(True)
        if self._on_active_changed is not None:
            self._on_active_changed(candidate)
        return True

    def _gives_way(self, active: OverlayWindow, replace_selection: bool) -> bool:
        """Whether `active` can be left for another window: at once with
        nothing selected, and otherwise only for a press or a key, and only
        with no ink to lose."""
        if (
            active._selection is None
            or active._picking_window
            or active._picking_monitor
        ):
            return True
        if not replace_selection or bool(active._marks):
            return False
        if active._armed_for_recording:
            if self._on_recording_reselect is None:
                return False
            self._on_recording_reselect()
            active._armed_for_recording = False
        return True

    def _dismiss(self) -> None:
        if self._closing:
            return
        self._closing = True
        # Hidden members too: a delayed snip hides the others, and one that
        # fails to come back must not leave them holding their frames.
        for member in self._members:
            member.close()
        if self._on_dismissed is not None:
            self._on_dismissed()

    def _hide_others(self, active_member: OverlayWindow) -> None:
        for member in self._members:
            if member is not active_member:
                member.hide()

    def _restore(
        self, active_member: OverlayWindow, captured: Frame | None
    ) -> Frame | None:
        """Bring every other window back after a delay, over its own part of
        `captured`, and hand `active_member` its part."""
        if captured is not None and _still_there(active_member, captured).isEmpty():
            raise MonitorGone("the monitor this snip was on has been disconnected")
        for member in list(self._members):
            if member is not active_member:
                self._restore_member(member, active_member, captured)
        if captured is None:
            return None
        return captured.crop(_still_there(active_member, captured))

    def _restore_member(
        self, member: OverlayWindow, active_member: OverlayWindow, captured: Frame | None
    ) -> None:
        if captured is not None:
            geometry = _still_there(member, captured)
            if geometry.isEmpty():
                # Out of the group before it closes, which would otherwise
                # end the session for every other monitor.
                self._members.remove(member)
                member._on_dismissed = None
                member.close()
                return
            member.replace_frame(captured.crop(geometry))
            member.adopt_preselection_state(active_member)
        member.show()


def _span(member: OverlayWindow) -> QRectF:
    return QRectF(member._frame.logical_origin, member._frame.logical_size)


def _still_there(member: OverlayWindow, captured: Frame) -> QRectF:
    """What of `member`'s monitor the new capture holds, absolute logical --
    empty once that monitor has been unplugged."""
    return _span(member).intersected(
        QRectF(captured.logical_origin, captured.logical_size)
    )
