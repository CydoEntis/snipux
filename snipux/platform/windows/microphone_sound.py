"""Hearing a microphone through WASAPI, the way `loopback.py` hears the
computer.

A recording that takes the microphone alone leaves it to Qt's recorder. One
that takes it with the computer's sound mixes the two itself, so it needs
the microphone's samples, stamped with the same clock as the computer's:
an ordinary shared-mode capture stream gives both, and is loopback without
the loopback flag.
"""

from __future__ import annotations

import ctypes

from . import loopback

# mmdeviceapi.h: IMMDeviceEnumerator's GetDevice, after
# GetDefaultAudioEndpoint; eCapture.
_ENUMERATOR_GET_DEVICE = 5
_E_CAPTURE = 1


class MicrophoneSource(loopback.LoopbackSource):
    """The input `device_id` names -- the id Qt gives the device, which is
    Windows' own endpoint id -- or the default one for "". Opened as it is
    constructed."""

    _FLOW = _E_CAPTURE
    _STREAM_FLAGS = 0

    def __init__(self, device_id: str = ""):
        self._wanted = device_id
        super().__init__()

    def moved(self) -> bool:
        """A microphone chosen by name stays the one recorded, whatever
        becomes the default."""
        return not self._wanted and super().moved()

    def _find_device(self) -> ctypes.c_void_p:
        if not self._wanted:
            return self._default_device()
        return loopback._fetch(
            self._enumerator, _ENUMERATOR_GET_DEVICE, "find the microphone",
            (ctypes.c_wchar_p,), self._wanted,
        )
