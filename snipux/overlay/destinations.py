"""The split button's destination, and the menu off its caret."""

from __future__ import annotations

from PySide6.QtCore import QRect

from snipux import design, platform
from snipux.flowbars import FlowMenu, MenuReopenGuard
from snipux.i18n import tr
from snipux.overlay.part import OverlayPart

# A destination, its name and line in the menu, and its key. The first is
# what the code goes by; the second is only ever shown.
_ROWS = (
    ("Copy", tr("Copy"), tr("Image on the clipboard, paste anywhere."), "C"),
    ("Save", tr("Save"), tr("Straight to your snips folder."), "S"),
    ("Open", tr("Open"), tr("Review window -- annotate, export."), "O"),
)
# `tokens.AFTER_CAPTURE` values and the face each puts on the button.
_FACES = {"instant": "Copy", "edit": "Copy", "save": "Save", "review": "Open"}
# And back. Copy is `edit`, not `instant`: that means finishing the moment a
# selection is committed, a stage already past when there is a bar to press.
# Pin has none: it opens a window of its own, and leaves `after` alone.
_OUTCOMES = {"Copy": "edit", "Save": "save", "Open": "review"}


class Destinations(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        self.menu: FlowMenu | None = None
        # Stops the press that dismissed the menu from reopening it.
        self._guard = MenuReopenGuard()

    def sync_face(self) -> None:
        """Put the chooser's destination on the button, so the caret is only
        for changing your mind. `edit` is no destination -- it is "put the
        bar up and let me decide" -- and shows Copy, the most-used ending and
        the cheapest to change away from.
        """
        face = _FACES.get(self.window.chooser.after, "Copy")
        self.window.bar.set_destination(face)

    def open_menu(self) -> None:
        """A top-level popup, as `FlowMenu` has to be: it paints over the hint
        strip, and a parent carrying an effect would trap it."""
        bar = self.window.bar
        if self._guard.blocks_reopen(bar._action):
            # The press that dismissed this menu, reaching the caret only
            # now that the popup has gone -- clicking the caret again has
            # to close the menu, not reopen it.
            return
        menu = FlowMenu(
            _menu_rows(), bar.destination(), design.tokens.FlowMetric.MENU_W_DEST, None,
            guard=self._guard,
        )
        # No parent to find this window through, so its glass is told.
        menu.glass.set_host(self.window)
        menu.chosen.connect(self._choose)
        anchor = bar._action
        top_left = anchor.mapToGlobal(anchor.rect().topLeft())
        menu.open_below(QRect(top_left, anchor.size()))
        self.menu = menu

    def _choose(self, destination: str) -> None:
        """Adopt `destination` for this snip, then fire it: the caret was
        opened to finish the snip a different way.

        The chooser's value with it, not only the button's face: that value
        is the `outcome` the caller reads to decide whether the editor
        opens. And before firing, which runs the whole capture. It is not
        written back to Settings.
        """
        window = self.window
        window.bar.set_destination(destination)
        after = _OUTCOMES.get(destination)
        if after is not None:
            window.chooser.set_after(after)
        window.bar._on_destination_activated(destination)


def _menu_rows() -> list[tuple[str, str, str, str, str]]:
    rows = [(name, label, note, key, "") for name, label, note, key in _ROWS]
    # Greyed with its reason rather than left out where it cannot work.
    current = platform.current
    reason = "" if current.can_pin() else current.pin_unavailable_reason()
    rows.append(("Pin", tr("Pin"), tr("Stays on top while you work elsewhere."), "P", reason))
    return rows
