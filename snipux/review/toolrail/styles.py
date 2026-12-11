"""What the image editor's next mark is drawn with.

Unlike the overlay's, one colour is shared by every tool; each tool still
remembers its own size.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtGui import QColor

from ... import shapes
from ...design import tokens
from ...marks import ToolStyle, ToolStyles
from . import sizes
from .spec import DEFAULT_COLOUR, RECENT_COLOURS, SIZES, TOOLS

# What Settings' per-tool defaults set that means the same thing here.
_SAVED_FIELDS = ("dash", "fill", "snap")


class EditorStyles(ToolStyles):
    def reset(self) -> None:
        self.recent: list[str] = []
        super().reset()
        self._styles = {tool: self._seed(tool) for tool in TOOLS}

    def configure(self, default_ink: str | None, overrides: dict[str, dict]) -> None:
        overrides = {tool: dict(fields) for tool, fields in overrides.items()}
        if (default_ink, overrides) == (self._default_ink, self._overrides):
            return
        self._default_ink = default_ink
        self._overrides = overrides
        self._styles = {tool: self._seed(tool) for tool in TOOLS}

    def _seed(self, tool: str | None) -> ToolStyle:
        saved = self._overrides.get(tool, {})
        style = ToolStyle(
            colour=self._default_ink or DEFAULT_COLOUR,
            size=4,
            box=False,
            **{name: saved[name] for name in _SAVED_FIELDS if name in saved},
        )
        size = SIZES.get(tool)
        if size is None:
            return style
        return replace(style, **sizes.style_fields(size, size.default))

    def update(self, tool: str, **changes) -> ToolStyle:
        style = replace(self.of(tool), **changes)
        size = SIZES.get(tool)
        if size is not None:
            value = sizes.of_style(size, style)
            if value != size.clamp(value):
                style = replace(style, **sizes.style_fields(size, size.clamp(value)))
        self._styles[tool] = style
        if "colour" in changes:
            self._share_colour(changes["colour"])
        return style

    def _share_colour(self, colour: str) -> None:
        for tool in TOOLS:
            self._styles[tool] = replace(self.of(tool), colour=colour)

    def remember_colour(self, colour: str) -> None:
        """A colour picked off the picture, kept behind the pop-up's +."""
        others = [each for each in self.recent if each != colour]
        self.recent = [colour, *others][:RECENT_COLOURS]

    def dress(self, mark):
        if isinstance(mark, shapes.Arrow):
            return replace(mark, both=self.of("arrow").both_heads)
        if isinstance(mark, shapes.StepMarker):
            return replace(mark, diameter=self.of("step").step_size)
        if isinstance(mark, shapes.Spotlight):
            return replace(mark, dim=self.of("spotlight").dim / 100)
        return mark

    def label_look(self, style: ToolStyle):
        return shapes.Text(
            colour=QColor(style.colour), stroke_width=tokens.STROKE_RANGE[0],
            text_size=style.text_size, box=style.box,
        )


# One for the whole process, as `marks.session_styles` is.
editor_styles = EditorStyles()
