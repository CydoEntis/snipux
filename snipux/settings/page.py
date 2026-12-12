"""What every page of Settings is."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import kit
from .writer import Writer

_SECTION_ABOVE = 28
_SECTION_BELOW = 10
_BETWEEN = 12


class Page(QWidget):
    """A title, a line under it, and what `build` adds.

    A subclass sets the class attributes and reads its settings in `build`.
    Nothing is collected or saved later: each control writes as it changes,
    through `bind`, `save` or `apply`.
    """

    identifier = ""
    name = ""             # in the sidebar, and the page's title
    summary = ""          # the line under the title
    icon = ""             # a `design.icon` name
    search: tuple[str, ...] = ()   # the settings the search box can find here

    def __init__(self, writer: Writer):
        super().__init__()
        self.writer = writer
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(0)
        self.column.addWidget(kit.title(self.name))
        self.column.addSpacing(6)
        self.column.addWidget(kit.subtitle(self.summary))
        self.build()
        # With a stretch of its own, or spare height is shared with the cards.
        self.column.addStretch(1)

    @classmethod
    def is_shown(cls) -> bool:
        """Whether the sidebar has this page at all."""
        return True

    def build(self) -> None:
        raise NotImplementedError

    @property
    def config_dir(self) -> Path | None:
        return self.writer.config_dir

    # -- layout -----------------------------------------------------------

    def add(self, widget: QWidget, *, gap: int = _BETWEEN) -> QWidget:
        """Put `widget` down the page, `gap` pixels under what is there."""
        self.column.addSpacing(gap)
        self.column.addWidget(widget)
        return widget

    def section(self, text: str, *widgets: QWidget, trailing: QWidget | None = None) -> None:
        """A heading, and `widgets` under it."""
        self.add(kit.SectionHeading(text, trailing), gap=_SECTION_ABOVE)
        for index, widget in enumerate(widgets):
            self.add(widget, gap=_BETWEEN if index else _SECTION_BELOW)

    # -- saving -----------------------------------------------------------

    def save(self, name: str, value) -> bool:
        return self.writer.save(name, value)

    def save_later(self, name: str, value) -> None:
        self.writer.save_later(name, value)

    def apply(self, name: str, write: Callable[[], bool], problem: str = "") -> bool:
        return self.writer.apply(name, write, problem)

    def apply_later(self, name: str, write: Callable[[], bool], problem: str = "") -> None:
        self.writer.later(name, write, problem)

    def bind(self, control, name: str) -> None:
        """Save `control`'s value as `name` whenever the user changes it."""
        control.changed.connect(lambda value: self.save(name, value))

    def bind_saving(self, block: kit.SavingBlock, folder: str, pattern: str) -> None:
        block.folder_changed.connect(lambda text: self.save_later(folder, text))
        block.pattern_changed.connect(lambda text: self.save_later(pattern, text))

    # -- looks ------------------------------------------------------------

    def restyle(self) -> None:
        """The accent changed. Only for a page that put it somewhere the
        window's stylesheet and a repaint do not reach."""
