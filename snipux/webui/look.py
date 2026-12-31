"""What Entis is told about how Snipux looks right now."""

from __future__ import annotations

from ..design import tokens
from ..rail import motion


def current_look() -> dict:
    return {
        "accent": tokens.Color.ACCENT,
        "accentInk": tokens.Color.ACCENT_FG,
        "accentSoft": tokens.Color.ACCENT_SOFT,
        "still": not motion.ENABLED,
    }
