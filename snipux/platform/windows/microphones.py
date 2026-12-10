"""Windows' microphones, as Qt sees them."""

from __future__ import annotations

from ..base.sound import Microphone


def list_microphones() -> list[Microphone]:
    # Imported here: QtMultimedia is slow to load, and only a recording asks.
    from PySide6.QtMultimedia import QMediaDevices

    return [
        Microphone(bytes(device.id()).decode("utf-8", "replace"), device.description())
        for device in QMediaDevices.audioInputs()
    ]
