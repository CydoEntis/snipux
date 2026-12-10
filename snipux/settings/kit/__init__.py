"""The components every page of Settings is built from.

Every control that holds a value has `value()`, `set_value()` and a
`changed` signal that only the user fires. Their looks come from
`stylesheet()`, which the window sets, and the accent from `palette.accent()`.
"""

from . import palette
from .buttons import Button, Chip, IconButton, LinkButton
from .card import Card
from .corners import CornerPicker
from .fields import Dropdown, Slider, TextField
from .flow import Flow, FlowLayout
from .focus import KeyboardFocus, paint_ring
from .keycaps import KeyCombo, Keycap
from .options import ChoiceButton, OptionList
from .pictures import PictureCards
from .row import SettingRow, ToggleRow
from .saving import SavingBlock
from .segmented import Segmented
from .style import stylesheet
from .swatches import Swatches
from .tags import Tag
from .text import (
    Badge,
    SectionHeading,
    code,
    description,
    label,
    preview,
    subtitle,
    title,
    warning,
)
from .toggle import Toggle

__all__ = [
    "Badge", "Button", "Card", "Chip", "ChoiceButton",
    "CornerPicker", "Dropdown", "Flow", "FlowLayout",
    "IconButton", "KeyCombo", "KeyboardFocus", "Keycap", "LinkButton", "OptionList",
    "PictureCards", "SavingBlock", "SectionHeading", "Segmented", "SettingRow", "Slider",
    "Swatches", "Tag", "TextField", "Toggle", "ToggleRow", "code", "description",
    "label", "paint_ring", "palette", "preview", "stylesheet", "subtitle", "title",
    "warning",
]
