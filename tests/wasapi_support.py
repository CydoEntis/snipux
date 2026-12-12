"""WASAPI built out of real vtables, for the code that listens through it.

Nobody can run that code where it is written, so what Windows' headers say
is written out here again: the order of every interface's methods, the
GUIDs, and the layout of the structures.
"""

import ctypes
from types import SimpleNamespace

import pytest

from snipux.platform.windows import loopback, wave_format
from snipux.platform.windows.com import GUID, guid

IUNKNOWN = ["QueryInterface", "AddRef", "Release"]
# mmdeviceapi.h and audioclient.h, in declaration order.
ENUMERATOR = [
    *IUNKNOWN, "EnumAudioEndpoints", "GetDefaultAudioEndpoint", "GetDevice",
    "RegisterEndpointNotificationCallback", "UnregisterEndpointNotificationCallback",
]
DEVICE = [*IUNKNOWN, "Activate", "OpenPropertyStore", "GetId", "GetState"]
CLIENT = [
    *IUNKNOWN, "Initialize", "GetBufferSize", "GetStreamLatency", "GetCurrentPadding",
    "IsFormatSupported", "GetMixFormat", "GetDevicePeriod", "Start", "Stop", "Reset",
    "SetEventHandle", "GetService",
]
CAPTURE = [*IUNKNOWN, "GetBuffer", "ReleaseBuffer", "GetNextPacketSize"]

DEVICE_INVALIDATED = ctypes.c_int32(0x88890004).value
UNSUPPORTED_FORMAT = ctypes.c_int32(0x88890008).value
NOT_FOUND = ctypes.c_int32(0x80070490).value
BUFFER_EMPTY = 0x08900001

HRESULT, THIS, OUT = ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p

# What each method takes after `this`, from the same headers.
SIGNATURES = {
    "GetDefaultAudioEndpoint": (ctypes.c_int, ctypes.c_int, OUT),
    "GetDevice": (OUT, OUT),
    "Activate": (OUT, ctypes.c_uint32, OUT, OUT),
    "GetId": (OUT,),
    "Initialize": (
        ctypes.c_int, ctypes.c_uint32, ctypes.c_int64, ctypes.c_int64, OUT, OUT,
    ),
    "GetMixFormat": (OUT,),
    "Start": (),
    "Stop": (),
    "GetService": (OUT, OUT),
    "GetBuffer": (OUT, OUT, OUT, OUT, OUT),
    "ReleaseBuffer": (ctypes.c_uint32,),
    "GetNextPacketSize": (OUT,),
}


def put(where, kind, value):
    ctypes.cast(where, ctypes.POINTER(kind))[0] = value


def extensible(rate=48000, channels=6, bits=32, sub=wave_format.SUBTYPE_FLOAT, mask=0x3F):
    made = wave_format.WaveFormatExtensible()
    made.format = wave_format.WaveFormat(
        0xFFFE, channels, rate, rate * channels * bits // 8, channels * bits // 8, bits, 22,
    )
    made.valid_bits_per_sample = bits
    made.channel_mask = mask
    made.sub_format = guid(sub)
    return made


FLOAT_STEREO = extensible(channels=2, mask=0x3)


class FakeWasapi:
    """One machine's sound. Every object is a real vtable of real function
    pointers, so a wrong slot or argument fails here as it would there."""

    def __init__(self, mix=FLOAT_STEREO):
        self.mix = mix
        self.device_name = "speakers"
        # eRender, which loopback listens to; eCapture for a microphone.
        self.flow = 0
        # The ids `GetDevice` knows.
        self.named = {}
        self.refuses = {}
        self.packets = []
        self.initialized = []
        self.calls = []
        self.freed = []
        self.released = []
        self.now_ticks = 50_000_000
        self._keep = []
        self.capture = self._object("capture", CAPTURE)
        self.clients = []
        self.device = self._object("device", DEVICE)
        self.enumerator = self._object("enumerator", ENUMERATOR)

    def _object(self, label, methods):
        slots = []
        for name in methods:
            if name == "Release":
                slot = ctypes.CFUNCTYPE(ctypes.c_uint32, THIS)(
                    lambda _this: self.released.append(label) or 0
                )
            elif name in SIGNATURES:
                slot = ctypes.CFUNCTYPE(HRESULT, THIS, *SIGNATURES[name])(
                    self._method(label, name)
                )
            else:
                slot = ctypes.CFUNCTYPE(HRESULT, THIS)(self._wrong(label, name))
            slots.append(slot)
        table = (ctypes.c_void_p * len(slots))(
            *[ctypes.cast(slot, ctypes.c_void_p).value for slot in slots]
        )
        instance = (ctypes.c_void_p * 1)(ctypes.addressof(table))
        self._keep += [slots, table, instance]
        return ctypes.addressof(instance)

    def _wrong(self, label, name):
        def called(_this):
            self.calls.append(f"WRONG {label}.{name}")
            return -1

        return called

    def _method(self, label, name):
        def called(_this, *args):
            self.calls.append(name)
            if name in self.refuses:
                return self.refuses[name]
            return getattr(self, name)(*args)

        return called

    def GetDefaultAudioEndpoint(self, flow, role, out):
        assert (flow, role) == (self.flow, 0)  # eConsole
        put(out, ctypes.c_void_p, self.device)
        return 0

    def GetDevice(self, name, out):
        if ctypes.wstring_at(name) not in self.named:
            return NOT_FOUND
        put(out, ctypes.c_void_p, self.device)
        return 0

    def Activate(self, iid, context, params, out):
        assert bytes(ctypes.cast(iid, ctypes.POINTER(GUID))[0]) == bytes(
            guid("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
        )
        assert context == 0x17 and params is None
        self.clients.append(self._object(f"client{len(self.clients)}", CLIENT))
        put(out, ctypes.c_void_p, self.clients[-1])
        return 0

    def GetId(self, out):
        name = ctypes.create_unicode_buffer(self.device_name)
        self._keep.append(name)
        put(out, ctypes.c_void_p, ctypes.addressof(name))
        return 0

    def GetMixFormat(self, out):
        put(out, ctypes.c_void_p, ctypes.addressof(self.mix))
        return 0

    def Initialize(self, share, flags, duration, period, wave, session):
        assert (share, duration, period, session) == (0, 10_000_000, 0, None)
        self.initialized.append((flags, wave_format.read(ctypes.c_void_p(wave))))
        return self.refuses.get(flags, 0)

    def Start(self):
        return 0

    Stop = Start

    def GetService(self, iid, out):
        assert bytes(ctypes.cast(iid, ctypes.POINTER(GUID))[0]) == bytes(
            guid("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
        )
        put(out, ctypes.c_void_p, self.capture)
        return 0

    def GetNextPacketSize(self, out):
        put(out, ctypes.c_uint32, self.packets[0][0] if self.packets else 0)
        return 0

    def GetBuffer(self, data, frames, flags, position, ticks):
        assert position is None
        count, samples, flag, at = self.packets[0]
        if samples is None:
            put(frames, ctypes.c_uint32, 0)
            return BUFFER_EMPTY
        buffer = ctypes.create_string_buffer(samples, len(samples))
        self._keep.append(buffer)
        put(data, ctypes.c_void_p, ctypes.addressof(buffer))
        put(frames, ctypes.c_uint32, count)
        put(flags, ctypes.c_uint32, flag)
        put(ticks, ctypes.c_uint64, at)
        return 0

    def ReleaseBuffer(self, frames):
        assert frames == self.packets.pop(0)[0]
        return 0


@pytest.fixture
def machine(monkeypatch):
    made = FakeWasapi()
    made.com = []

    def initialize(_reserved, model):
        made.com.append(("init", model))
        return made.refuses.get("CoInitializeEx", 0)

    def create(clsid, _outer, _context, iid, out):
        assert bytes(clsid._obj) == bytes(guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}"))
        assert bytes(iid._obj) == bytes(guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}"))
        out._obj.value = made.enumerator
        return 0

    def counter(value):
        return lambda out: setattr(out._obj, "value", value()) or 1

    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(
        ole32=SimpleNamespace(
            CoInitializeEx=initialize, CoCreateInstance=create,
            CoUninitialize=lambda: made.com.append(("uninit",)),
            CoTaskMemFree=lambda pointer: made.freed.append(pointer.value),
        ),
        kernel32=SimpleNamespace(
            QueryPerformanceFrequency=counter(lambda: 10_000_000),
            QueryPerformanceCounter=counter(lambda: made.now_ticks),
        ),
    ), raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    monkeypatch.setattr(loopback, "time", SimpleNamespace(perf_counter=lambda: 100.0))
    yield made
    assert not [call for call in made.calls if call.startswith("WRONG")]
