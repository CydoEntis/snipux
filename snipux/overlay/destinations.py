"""How a snip finishes: what the accent button does, and the menu of the other
ways."""

from __future__ import annotations

from snipux import platform, setup_desktop
from snipux.overlay.part import OverlayPart

# A destination -> the `tokens.AFTER_CAPTURE` value that means it. Copy is
# `edit`, not `instant`: that means finishing the moment a selection is
# committed, a stage already past when there is a rail to press. Pin has
# none: it opens a window of its own, and leaves `after` alone.
_OUTCOMES = {"Copy": "edit", "Save": "save", "Open": "review"}


class Destinations(OverlayPart):
    def primary(self) -> str:
        """What the green button and Enter do: "Copy", "Save" or "Open"
        (Edit). The chooser's value, which is Settings' unless this snip was
        told otherwise."""
        after = self.window.chooser.after
        if after == "review":
            return "Open"
        saves = after == "save" or (after == "instant" and setup_desktop.load_instant_saves())
        return "Save" if saves else "Copy"

    def sync_face(self) -> None:
        primary = self.primary()
        copies_too = primary == "Save" and setup_desktop.load_copy_on_save()
        self.window.bar.set_destination(primary, copies_too)

    def open_menu(self) -> None:
        self.window.menus.toggle("finish")

    @property
    def menu(self):
        return self.window.menus.finish

    def prepare_menu(self) -> None:
        # Greyed with its reason rather than left out where it cannot work.
        current = platform.current
        reason = "" if current.can_pin() else current.pin_unavailable_reason()
        self.menu.prepare(self.primary(), reason)

    def pick(self, destination: str) -> None:
        """A pick from the menu: finish that way, and from now on."""
        _remember(destination)
        self.run(destination)

    def run(self, destination: str) -> None:
        """Finish this snip `destination`'s way, once. Nothing is written back
        to Settings.

        The chooser's value goes with it, ahead of firing: that value is the
        `outcome` the caller reads to decide whether the editor opens.
        """
        after = _OUTCOMES.get(destination)
        if after is not None:
            self.window.chooser.set_after(after)
        self.window.bar._on_destination_activated(destination)


def _remember(destination: str) -> None:
    """Into the setting "Finish with" reads. Pin is not one of its choices."""
    after = _OUTCOMES.get(destination)
    if after is None:
        return
    if after != "review" and setup_desktop.load_after_capture() == "instant":
        # Still finishing right away: only whether that copies or saves.
        setup_desktop.save_instant_saves(after == "save")
        return
    setup_desktop.save_after_capture(after)
