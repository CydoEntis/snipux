"""What each tool's next mark is drawn with."""

from __future__ import annotations

from dataclasses import dataclass, replace

from snipux.design import tokens

# A label's typefaces (`snipux.shapes.fonts`) and the sizes it comes in, in
# logical pixels.
TEXT_FONTS = ("sans", "serif", "mono", "hand")
TEXT_SIZE_RANGE = (10, 96)
TEXT_SIZE_DEFAULT = 22


@dataclass(frozen=True)
class ToolStyle:
    """What one tool's next mark is drawn with.

    Every tool carries every field whether it uses it or not, the way the
    handoff's per-tool style does; `begin_stroke` passes `fill` and `dash` on
    only to a shape that has them, and `tokens.STYLE_SECTIONS` is what says
    which fields a tool's popover offers. `colour` is a hex string, the form
    the swatches are in.
    """

    colour: str
    size: int
    dash: str = "solid"
    fill: str = "outline"
    strength: int = tokens.Metric.BLUR_DEFAULT
    # A `SNAP_CYCLE` name: whether a highlighter sweep fits itself to the
    # text under it on release (`snap_to_text`).
    snap: str = "text"
    # A `STAMP_KINDS` name: which stamp the stamp tool puts down next.
    stamp: str = tokens.STAMP_DEFAULT
    # A label's, and only a label's. `size` stays the stroke width.
    font: str = TEXT_FONTS[0]
    text_size: int = TEXT_SIZE_DEFAULT
    bold: bool = True
    box: bool = True
    # The image editor's own: an arrow with two heads, a step badge's
    # diameter, and how dark a spotlight leaves the rest, in percent.
    both_heads: bool = False
    step_size: int = tokens.Metric.STEP_D
    dim: int = 55
    # A pen's: which kind it is (`shapes.PEN_KINDS`) and how opaque, in
    # percent. Picking a kind sets its opacity (`PEN_OPACITY`).
    pen: str = "pen"
    opacity: int = 100
    # The number the first step badge gets.
    step_start: int = 1


# The opacity each kind of pen starts at, in percent.
PEN_OPACITY = {"pen": 100, "pencil": 85, "marker": 60}
OPACITY_RANGE = (10, 100)
STEP_SIZE_RANGE = (16, 56)


def _clamped(value: int, bounds: tuple[int, int]) -> int:
    low, high = bounds
    return max(low, min(value, high))


class ToolStyles:
    """Each tool's style, kept apart: setting a dashed red box leaves the pen
    the acid line it was.

    Seeded from `tokens.DEFAULT_STYLE`, under whatever the user saved as
    their own defaults in Settings (`configure`), and never written to disk
    -- the handoff's state model is explicit that a per-snip override must
    not silently change the user's preferences.

    A redaction's strength is its own too, rather than one strength the blur
    and pixelate tools share: the same number is a light smudge to one and
    coarse blocks to the other.
    """

    def __init__(self) -> None:
        self._styles: dict[str, ToolStyle] = {}
        self._default_ink: str | None = None
        self._overrides: dict[str, dict] = {}
        self.reset()

    def reset(self) -> None:
        """Every tool back to its first-run seed, with no saved defaults."""
        self._default_ink = None
        self._overrides = {}
        self._styles = {tool: self._seed(tool) for tool in tokens.TOOLS}

    def configure(self, default_ink: str | None, overrides: dict[str, dict]) -> None:
        """Seed every tool from the user's saved defaults: `default_ink` for
        every tool that draws in a colour, or None for each tool's own, and
        `overrides` -- tool -> the `tokens.STYLE_SECTIONS` fields set for it
        alone, which win over both (`setup_desktop.load_style_defaults`).

        Only a change re-seeds. Every overlay and review window calls this
        as it opens, and the same settings again must leave a style set
        mid-session as it was -- a colour picked on one snip is still
        picked on the next. New settings are the user saying what tools
        should start with, so they replace what the session had.
        """
        overrides = {tool: dict(fields) for tool, fields in overrides.items()}
        if (default_ink, overrides) == (self._default_ink, self._overrides):
            return
        self._default_ink = default_ink
        self._overrides = overrides
        self._styles = {tool: self._seed(tool) for tool in tokens.TOOLS}

    def _seed(self, tool: str | None) -> ToolStyle:
        seed = tokens.DEFAULT_STYLE.get(tool, tokens.DEFAULT_STYLE_OTHER)
        own = self._overrides.get(tool, {})
        colour = seed["color"]
        # Only a tool whose popover offers a colour takes the default ink:
        # the rest have none to take, and a blur seeded "red" would only
        # confuse the next thing to read it.
        if "color" in tokens.STYLE_SECTIONS.get(tool, []):
            colour = own.get("color") or self._default_ink or colour
        return ToolStyle(
            colour=colour,
            size=own.get("size", seed["size"]),
            dash=own.get("dash", seed["dash"]),
            fill=own.get("fill", seed["fill"]),
            strength=own.get("strength", tokens.Metric.BLUR_DEFAULT),
            snap=own.get("snap", seed.get("snap", "text")),
        )

    def of(self, tool: str | None) -> ToolStyle:
        """`tool`'s style. None -- nothing armed yet -- has the seed every
        tool without one of its own starts from.
        """
        return self._styles.get(tool) or self._seed(tool)

    def update(self, tool: str, **changes) -> ToolStyle:
        """Change `tool`'s style and return what it is now, with its size and
        strength held inside `tokens.STROKE_RANGE` and `STRENGTH_RANGE`.
        """
        style = replace(self.of(tool), **changes)
        style = replace(
            style,
            size=_clamped(style.size, tokens.STROKE_RANGE),
            strength=_clamped(style.strength, tokens.STRENGTH_RANGE),
            text_size=_clamped(style.text_size, TEXT_SIZE_RANGE),
            opacity=_clamped(style.opacity, OPACITY_RANGE),
            step_size=_clamped(style.step_size, STEP_SIZE_RANGE),
            step_start=max(1, style.step_start),
        )
        self._styles[tool] = style
        return style

    def dress(self, mark):
        """`mark`, just begun, with whatever of this style `begin_stroke` does
        not carry. None here: the overlay and the player draw all they have."""
        return mark

    def stroke_style(self, tool: str | None) -> dict:
        """What `begin_stroke` takes of `tool`'s style besides its colour:
        both the overlay and the editor start their marks with all of it."""
        style = self.of(tool)
        return dict(
            stroke_width=style.size, blur_strength=style.strength, fill=style.fill,
            dash=style.dash, stamp=style.stamp, pen=style.pen, opacity=style.opacity,
            both_heads=style.both_heads, dim=style.dim,
        )

    def label_look(self, style: ToolStyle):
        """The label a new one takes its typeface, size and box from, or None
        for the plain one sized by the stroke."""
        return None


# One for the whole process. The handoff has per-tool style persist across
# snips within a session, and every overlay and review window is built fresh,
# so the style has to live somewhere that outlives each of them.
session_styles = ToolStyles()
