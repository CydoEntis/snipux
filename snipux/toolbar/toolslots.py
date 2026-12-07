"""The bar's tool slots: which sibling each family shows, and which is armed."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from snipux import design
from snipux.i18n import tr

from .buttons import _IconButton
from .tools import FAMILY_TOOLTIP_TAILS, MENU_SLOTS, family_of, tool_glyph, tool_tooltip

# The spec's own wording for what a family's notch opens.
_NOTCH_TOOLTIPS = {
    "shapes": tr("Choose a shape"), "redact": tr("Redaction mode"),
    "stamp": tr("Choose a stamp"),
}


def _slot_tooltip(slot: str, tool: str) -> str:
    tail = FAMILY_TOOLTIP_TAILS.get(slot)
    return f"{tool_tooltip(tool)} · {tail}" if tail else tool_tooltip(tool)


class ToolSlots(QObject):
    """The row of tool buttons, which the bar lays out.

    Two of the slots hold families (`tokens.FAMILIES`). A family slot shows
    whichever sibling was used last, a notch in its corner asks for the
    family's menu, and each sibling keeps its own shortcut. The stamp slot
    is one tool, with a notch for the menu of stamps it puts down.
    """

    # A slot pressed for the tool it shows, before anything is armed.
    picked = Signal(str)
    # "shapes", "redact" or "stamp": the notch was pressed, or the slot
    # right-clicked.
    familyMenuRequested = Signal(str)
    hovered = Signal(str)
    unhovered = Signal()

    def __init__(self, slots: list[str], parent: QObject):
        super().__init__(parent)
        self._active_tool: str | None = None
        # The sibling each family slot shows, and arms when clicked: the one
        # used last, starting from the first.
        self._family_choice = {
            family: siblings[0] for family, siblings in design.tokens.FAMILIES.items()
        }
        self.buttons: dict[str, _IconButton] = {slot: self._build(slot) for slot in slots}

    def _build(self, slot: str) -> _IconButton:
        tool = self._family_choice.get(slot, slot)
        button = _IconButton(tool_glyph(tool), _slot_tooltip(slot, tool), name=tool)
        button.clicked.connect(lambda checked=False, s=slot: self._on_clicked(s))
        if slot in MENU_SLOTS:
            notch = button.add_notch(_NOTCH_TOOLTIPS[slot])
            notch.clicked.connect(lambda s=slot: self._on_clicked(s))
            button.rightClicked.connect(lambda s=slot: self.familyMenuRequested.emit(s))
        button.hovered.connect(self.hovered)
        button.unhovered.connect(self.unhovered)
        return button

    def _on_clicked(self, slot: str) -> None:
        """Pick the slot's tool: for a family, the sibling it is showing. A
        family slot whose sibling is already armed asks for the family's
        menu instead, so a second click opens it and a third closes it (#77).

        A click never moves on to the next sibling. The menu is how to reach
        another, and each has its key; a click that sometimes changed what
        the slot draws would make the one gesture used most the one that
        cannot be trusted. A click on an armed slot changed nothing at all,
        so opening the menu costs the first click none of its certainty --
        and the pointer is no longer sent to the notch alone to find it.

        The notch comes here too. It used to open the menu whatever was
        armed, so a first click that landed in that corner of the slot left
        the old tool armed and a menu in the way.

        No pick is reported when the menu is: a pick closes the bar's menus,
        this one included.
        """
        tool = self._family_choice.get(slot, slot)
        if slot in MENU_SLOTS and tool == self._active_tool:
            self.familyMenuRequested.emit(slot)
            return
        self.picked.emit(tool)

    @property
    def active_tool(self) -> str | None:
        return self._active_tool

    def set_active(self, tool: str | None) -> None:
        """Mark `tool`'s slot active and every other slot idle -- a family
        slot reads active for any of its siblings."""
        self._active_tool = tool
        family = family_of(tool)
        for slot, button in self.buttons.items():
            button.set_active(slot in (tool, family))

    def show_sibling(self, tool: str) -> None:
        """Make a family sibling the one its slot shows, and so the one a
        plain click on that slot arms next."""
        family = family_of(tool)
        if family is None:
            return
        self._family_choice[family] = tool
        button = self.buttons[family]
        button.set_glyph(tool, tool_glyph(tool))
        button.setToolTip(_slot_tooltip(family, tool))

    def family_choice(self, family: str) -> str:
        """The sibling `family`'s slot shows."""
        return self._family_choice[family]

    def next_redaction(self) -> str:
        """The sibling the redaction slot shows, or, when a redaction tool is
        already armed, the next one after it."""
        siblings = design.tokens.FAMILIES["redact"]
        if self._active_tool in siblings:
            return siblings[(siblings.index(self._active_tool) + 1) % len(siblings)]
        return self._family_choice["redact"]
