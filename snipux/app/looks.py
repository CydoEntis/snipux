"""The accent colour from Settings, put into effect."""

from __future__ import annotations

from snipux import platform, setup_desktop
from snipux.design import theme, tokens


def apply_accent() -> None:
    colours = {name: colour for name, _label, colour in tokens.ACCENTS}
    colour = colours[setup_desktop.load_accent()]
    theme.apply(colour if colour is not None else platform.current.desktop_accent())
