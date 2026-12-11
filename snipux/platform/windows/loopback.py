"""Hearing what the computer plays, through WASAPI loopback and bare `ctypes`.

Loopback is an ordinary shared-mode capture stream opened on an *output*
device: it hands back the mix being played, and nothing at all while nothing
is. No permission is asked for and no driver is needed.
"""

from __future__ import annotations

import ctypes
import time

from . import wave_format
from ..base.sound import SoundFormat, SoundLost, SoundPacket, SoundSource
from .com import GUID, com_call, guid

# mmdeviceapi.h and audioclient.h.
CLSID_MM_DEVICE_ENUMERATOR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
IID_MM_DEVICE_ENUMERATOR = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
IID_AUDIO_CLIENT = "{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}"
IID_AUDIO_CAPTURE_CLIENT = "{C8ADBD64-E71E-48A0-A4DE-185C395CD317}"

# Vtable slots, counted from IUnknown's three, in the order those headers
# declare the methods.
_RELEASE = 2
_ENUMERATOR_GET_DEFAULT_ENDPOINT = 4
_DEVICE_ACTIVATE = 3
_DEVICE_GET_ID = 5
_CLIENT_INITIALIZE = 3
_CLIENT_GET_MIX_FORMAT = 8
_CLIENT_START = 10
_CLIENT_STOP = 11
_CLIENT_GET_SERVICE = 14
_CAPTURE_GET_BUFFER = 3
_CAPTURE_RELEASE_BUFFER = 4
_CAPTURE_GET_NEXT_PACKET_SIZE = 5

_COINIT_MULTITHREADED = 0x0
_CLSCTX_ALL = 0x17
_E_RENDER = 0
_E_CONSOLE = 0

_SHARED = 0
_LOOPBACK = 0x00020000
# Windows' own mixer and resampler between the device's format and ours.
_CONVERT = 0x80000000 | 0x08000000

_SILENT = 0x2
_TIMESTAMP_ERROR = 0x4

_TICKS_PER_SECOND = 10_000_000
# A second, so a Python that was held up for a while loses nothing.
_BUFFER_TICKS = _TICKS_PER_SECOND
# No read takes longer than this many packets: a driver that never says it
# is empty must not hold the thread.
_MOST_PACKETS = 1000

# What the recorder takes, and what nearly every device already mixes at.
WANTED = SoundFormat(rate=48000, channels=2, bits=32, is_float=True)

# Sized, unlike `c_long`, so a failure is negative wherever the tests run.
_HRESULT = ctypes.c_int32
_POINTER = ctypes.POINTER(ctypes.c_void_p)


def _check(hresult: int, doing: str) -> None:
    if hresult < 0:
        raise SoundLost(f"{doing}: {hresult & 0xFFFFFFFF:#010x}")


def _call(interface: ctypes.c_void_p, slot: int, doing: str, argtypes=(), *args) -> None:
    _check(com_call(interface, slot, _HRESULT, *argtypes)(interface, *args), doing)


def _fetch(interface: ctypes.c_void_p, slot: int, doing: str, argtypes=(), *args):
    """Call a method whose last argument is where it puts a pointer."""
    found = ctypes.c_void_p()
    _call(interface, slot, doing, (*argtypes, _POINTER), *args, ctypes.byref(found))
    if not found:
        raise SoundLost(f"{doing}: nothing came back")
    return found


def _release(interface: ctypes.c_void_p) -> None:
    com_call(interface, _RELEASE, ctypes.c_ulong)(interface)


class LoopbackSource(SoundSource):
    """The default output device, opened as it is constructed.

    `microphone.py` opens an input the same way: which device, and the one
    flag that makes this loopback, are all that differ.
    """

    # Which way the devices looked for face, and how the stream is opened.
    _FLOW = _E_RENDER
    _STREAM_FLAGS = _LOOPBACK

    def __init__(self):
        self._ole32 = ctypes.windll.ole32
        self._kernel32 = ctypes.windll.kernel32
        self._held: list[ctypes.c_void_p] = []
        self._client: ctypes.c_void_p | None = None
        _check(self._ole32.CoInitializeEx(None, _COINIT_MULTITHREADED), "start COM")
        try:
            self._open()
        except BaseException:
            self.close()
            raise

    def read(self) -> list[SoundPacket]:
        packets = []
        while len(packets) < _MOST_PACKETS:
            packet = self._next_packet() if self._waiting_frames() else None
            if packet is None:
                break
            packets.append(packet)
        return packets

    def moved(self) -> bool:
        device = self._default_device()
        try:
            return self._id_of(device) != self._device_id
        finally:
            _release(device)

    def close(self) -> None:
        try:
            if self._client is not None:
                com_call(self._client, _CLIENT_STOP, _HRESULT)(self._client)
            while self._held:
                _release(self._held.pop())
        except OSError as exc:
            print(f"Note: could not let go of the sound output cleanly: {exc}")
        finally:
            self._client = None
            self._ole32.CoUninitialize()

    def _hold(self, interface: ctypes.c_void_p) -> ctypes.c_void_p:
        self._held.append(interface)
        return interface

    def _open(self) -> None:
        self._frequency = self._counter(self._kernel32.QueryPerformanceFrequency)
        self._enumerator = self._hold(self._new_enumerator())
        device = self._hold(self._find_device())
        self._device_id = self._id_of(device)
        client = self._listening_client(device)
        self._capture = self._hold(_fetch(
            client, _CLIENT_GET_SERVICE, "ask for the sound",
            (ctypes.POINTER(GUID),), ctypes.byref(guid(IID_AUDIO_CAPTURE_CLIENT)),
        ))
        _call(client, _CLIENT_START, "start listening")
        self._client = client

    def _new_enumerator(self) -> ctypes.c_void_p:
        enumerator = ctypes.c_void_p()
        _check(self._ole32.CoCreateInstance(
            ctypes.byref(guid(CLSID_MM_DEVICE_ENUMERATOR)), None, _CLSCTX_ALL,
            ctypes.byref(guid(IID_MM_DEVICE_ENUMERATOR)), ctypes.byref(enumerator),
        ), "list the sound outputs")
        return enumerator

    def _find_device(self) -> ctypes.c_void_p:
        """The device to listen to."""
        return self._default_device()

    def _default_device(self) -> ctypes.c_void_p:
        return _fetch(
            self._enumerator, _ENUMERATOR_GET_DEFAULT_ENDPOINT, "find the sound device",
            (ctypes.c_int, ctypes.c_int), self._FLOW, _E_CONSOLE,
        )

    def _id_of(self, device: ctypes.c_void_p) -> str:
        name = _fetch(device, _DEVICE_GET_ID, "name the sound output")
        try:
            return ctypes.wstring_at(name.value)
        finally:
            self._ole32.CoTaskMemFree(name)

    def _activate(self, device: ctypes.c_void_p) -> ctypes.c_void_p:
        return self._hold(_fetch(
            device, _DEVICE_ACTIVATE, "open the sound output",
            (ctypes.POINTER(GUID), ctypes.c_uint32, ctypes.c_void_p),
            ctypes.byref(guid(IID_AUDIO_CLIENT)), _CLSCTX_ALL, None,
        ))

    def _listening_client(self, device: ctypes.c_void_p) -> ctypes.c_void_p:
        """A client listening to `device`: in the format asked for where the
        device mixes at it or Windows will convert, else in the device's own."""
        client = self._activate(device)
        mix = _fetch(client, _CLIENT_GET_MIX_FORMAT, "ask how the sound is mixed")
        try:
            own = wave_format.read(mix)
            if not _same_samples(own):
                converted = self._converting_client(device)
                if converted is not None:
                    self.format = WANTED
                    return converted
            if own is None:
                raise SoundLost("the sound is mixed in a way that cannot be read")
            self._initialize(client, self._STREAM_FLAGS, mix)
            self.format = own
            return client
        finally:
            self._ole32.CoTaskMemFree(mix)

    def _converting_client(self, device: ctypes.c_void_p) -> ctypes.c_void_p | None:
        # A client of its own: one that refused a format cannot be asked again.
        client = self._activate(device)
        wanted = wave_format.build(WANTED)
        try:
            self._initialize(
                client, self._STREAM_FLAGS | _CONVERT,
                ctypes.cast(ctypes.byref(wanted), ctypes.c_void_p),
            )
        except SoundLost:
            return None
        return client

    @staticmethod
    def _initialize(client: ctypes.c_void_p, flags: int, wave: ctypes.c_void_p) -> None:
        _call(
            client, _CLIENT_INITIALIZE, "listen to the sound output",
            (ctypes.c_int, ctypes.c_uint32, ctypes.c_longlong, ctypes.c_longlong,
             ctypes.c_void_p, ctypes.c_void_p),
            _SHARED, flags, _BUFFER_TICKS, 0, wave, None,
        )

    def _waiting_frames(self) -> int:
        frames = ctypes.c_uint32()
        _call(
            self._capture, _CAPTURE_GET_NEXT_PACKET_SIZE, "hear the sound",
            (ctypes.POINTER(ctypes.c_uint32),), ctypes.byref(frames),
        )
        return frames.value

    def _next_packet(self) -> SoundPacket | None:
        data, frames, flags = ctypes.c_void_p(), ctypes.c_uint32(), ctypes.c_uint32()
        played = ctypes.c_uint64()
        _call(
            self._capture, _CAPTURE_GET_BUFFER, "hear the sound",
            (_POINTER, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
             ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint64)),
            ctypes.byref(data), ctypes.byref(frames), ctypes.byref(flags),
            None, ctypes.byref(played),
        )
        if not frames.value:
            return None
        silent = flags.value & _SILENT or not data
        samples = None if silent else ctypes.string_at(
            data, frames.value * self.format.frame_bytes
        )
        _call(
            self._capture, _CAPTURE_RELEASE_BUFFER, "hear the sound",
            (ctypes.c_uint32,), frames.value,
        )
        known = played.value and not flags.value & _TIMESTAMP_ERROR
        at = self._played_at(played.value) if known else self._just_now(frames.value)
        return SoundPacket(at, frames.value, samples)

    def _just_now(self, frames: int) -> float:
        return time.perf_counter() - frames / self.format.rate

    def _played_at(self, ticks: int) -> float:
        """The performance counter, which the packet is stamped with in
        hundreds of nanoseconds, as `time.perf_counter`."""
        now = self._counter(self._kernel32.QueryPerformanceCounter) / self._frequency
        return time.perf_counter() - (now - ticks / _TICKS_PER_SECOND)

    @staticmethod
    def _counter(query) -> int:
        value = ctypes.c_int64()
        query(ctypes.byref(value))
        return value.value or 1


def _same_samples(own: SoundFormat | None) -> bool:
    """Whether `own` is what the recorder takes, whatever its speakers are
    called."""
    return own is not None and (own.rate, own.channels, own.bits, own.is_float) == (
        WANTED.rate, WANTED.channels, WANTED.bits, WANTED.is_float
    )
