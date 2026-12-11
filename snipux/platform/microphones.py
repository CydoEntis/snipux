"""The microphones there are to choose from.

Asked here rather than of `platform.current`: it is a list and a reason,
with nothing else about the platform in either.
"""

from __future__ import annotations

from snipux import platform
from snipux.i18n import tr

from .base.sound import Microphone


def unavailable_reason() -> str:
    """Why no microphone can be chosen here; "" where one can."""
    name = platform.os_name()
    if name == "Linux":
        from .linux import microphones

        return microphones.unavailable_reason()
    if name == "Windows":
        return ""
    return tr("Choosing a microphone is not possible on this system")


def list_microphones() -> list[Microphone]:
    """Every input device, in the system's own order. Empty where there is
    none, or none can be asked about."""
    if unavailable_reason():
        return []
    if platform.os_name() == "Linux":
        from .linux import microphones
    else:
        from .windows import microphones
    return microphones.list_microphones()
