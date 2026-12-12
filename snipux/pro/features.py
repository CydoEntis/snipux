"""The features that need Snipux Pro, by id.

Moving a feature between Free and Pro is one line here: a feature that is not
listed is free, and every gate in the code asks by id. Names are what the
locked card says: "<name> is part of Snipux Pro".
"""

from __future__ import annotations

from ..i18n import tr

PRO_FEATURES: dict[str, str] = {
    # On its own branch (feat/instant-replay) until it lands; its gate is
    # `gate.allow("instant_replay")` where it starts.
    "instant_replay": tr("Instant replay"),
    "ai_tool": tr("The AI tool"),
    "record_steps": tr("Record steps"),
    "close_ups": tr("Zoom in a recording"),
    "cut_silence": tr("Cut silence"),
    "speed_up": tr("Speeding up a recording"),
    "hide_sensitive_recordings": tr("Hide sensitive in recordings"),
    "backdrop": tr("Backdrop"),
}


def is_pro(feature: str) -> bool:
    return feature in PRO_FEATURES


def name_of(feature: str) -> str:
    return PRO_FEATURES.get(feature, feature)
