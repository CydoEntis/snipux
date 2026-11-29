"""WASAPI loopback, against COM objects built out of real vtables.

Nobody can run this where it is written, so what Windows' headers say is
written out here again and checked: the order of every interface's methods,
the GUIDs, and the layout of the structures.
"""

import ctypes
import re
import struct
from types import SimpleNamespace

import pytest

from snipux.platform.base.sound import SoundFormat, SoundLost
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
        assert (flow, role) == (0, 0)  # eRender, eConsole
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


class TestWhatTheHeadersSay:
    @pytest.mark.parametrize("slot, methods, name", [
        ("_RELEASE", IUNKNOWN, "Release"),
        ("_ENUMERATOR_GET_DEFAULT_ENDPOINT", ENUMERATOR, "GetDefaultAudioEndpoint"),
        ("_DEVICE_ACTIVATE", DEVICE, "Activate"),
        ("_DEVICE_GET_ID", DEVICE, "GetId"),
        ("_CLIENT_INITIALIZE", CLIENT, "Initialize"),
        ("_CLIENT_GET_MIX_FORMAT", CLIENT, "GetMixFormat"),
        ("_CLIENT_START", CLIENT, "Start"),
        ("_CLIENT_STOP", CLIENT, "Stop"),
        ("_CLIENT_GET_SERVICE", CLIENT, "GetService"),
        ("_CAPTURE_GET_BUFFER", CAPTURE, "GetBuffer"),
        ("_CAPTURE_RELEASE_BUFFER", CAPTURE, "ReleaseBuffer"),
        ("_CAPTURE_GET_NEXT_PACKET_SIZE", CAPTURE, "GetNextPacketSize"),
    ])
    def test_each_method_is_called_at_its_own_slot(self, slot, methods, name):
        assert getattr(loopback, slot) == methods.index(name)

    def test_a_wave_format_is_packed_to_eighteen_bytes(self):
        assert ctypes.sizeof(wave_format.WaveFormat) == 18
        assert [
            getattr(wave_format.WaveFormat, name).offset
            for name, _kind in wave_format.WaveFormat._fields_
        ] == [0, 2, 4, 8, 12, 14, 16]

    def test_an_extensible_one_to_forty(self):
        assert ctypes.sizeof(wave_format.WaveFormatExtensible) == 40
        assert wave_format.WaveFormatExtensible.channel_mask.offset == 20
        assert wave_format.WaveFormatExtensible.sub_format.offset == 24

    def test_a_guid_is_sixteen_bytes_in_the_order_windows_keeps_it(self):
        literal = loopback.IID_AUDIO_CLIENT
        hexed = re.sub("[{}-]", "", literal)
        expected = struct.pack(
            "<IHH", int(hexed[:8], 16), int(hexed[8:12], 16), int(hexed[12:16], 16)
        ) + bytes.fromhex(hexed[16:])

        assert bytes(guid(literal)) == expected


class TestReadingAFormat:
    def test_a_surround_float_mix(self):
        mix = extensible(rate=44100)

        assert wave_format.read(ctypes.cast(ctypes.byref(mix), ctypes.c_void_p)) == SoundFormat(44100, 6, 32, True, 0x3F)

    def test_plain_sixteen_bit(self):
        plain = wave_format.build(SoundFormat(44100, 2, 16, False))

        assert wave_format.read(
            ctypes.cast(ctypes.byref(plain), ctypes.c_void_p)
        ) == SoundFormat(44100, 2, 16, False)

    def test_what_is_neither_pcm_nor_float_is_not_guessed_at(self):
        odd = extensible(sub="{00000092-0000-0010-8000-00AA00389B71}")  # AC-3

        assert wave_format.read(ctypes.cast(ctypes.byref(odd), ctypes.c_void_p)) is None


class TestOpening:
    def test_the_default_output_is_opened_in_its_own_format(self, machine):
        source = loopback.LoopbackSource()

        assert source.format == SoundFormat(48000, 2, 32, True, 0x3)
        assert machine.initialized == [(0x00020000, source.format)]
        assert machine.calls[-1] == "Start"

    def test_com_is_started_and_let_go_of_with_everything_else(self, machine):
        source = loopback.LoopbackSource()
        source.close()

        assert machine.com == [("init", 0), ("uninit",)]
        assert "Stop" in machine.calls
        assert machine.released == ["capture", "client0", "device", "enumerator"]
        assert ctypes.addressof(machine.mix) in machine.freed
        assert len(machine.freed) == 2  # and the device's name

    def test_windows_converts_a_mix_the_recorder_does_not_take(self, machine):
        machine.mix = extensible(rate=44100)

        source = loopback.LoopbackSource()

        assert source.format == loopback.WANTED
        assert machine.initialized == [
            (0x00020000 | 0x80000000 | 0x08000000, loopback.WANTED)
        ]

    def test_and_if_it_will_not_the_mix_is_taken_as_it_is(self, machine):
        machine.mix = extensible(rate=44100)
        machine.refuses[0x88020000] = UNSUPPORTED_FORMAT

        source = loopback.LoopbackSource()

        assert source.format == SoundFormat(44100, 6, 32, True, 0x3F)
        assert len(machine.clients) == 2  # a refused client is not asked twice

    def test_a_mix_that_cannot_be_read_or_converted_is_lost_sound(self, machine):
        machine.mix = extensible(sub="{00000092-0000-0010-8000-00AA00389B71}")
        machine.refuses[0x88020000] = UNSUPPORTED_FORMAT

        with pytest.raises(SoundLost, match="cannot be read"):
            loopback.LoopbackSource()

    @pytest.mark.parametrize("step", [
        "GetDefaultAudioEndpoint", "GetId", "Activate", "GetMixFormat", "Initialize",
        "GetService", "Start",
    ])
    def test_whatever_fails_everything_is_let_go_of(self, machine, step):
        machine.refuses[step] = NOT_FOUND

        with pytest.raises(SoundLost, match="0x80070490"):
            loopback.LoopbackSource()

        assert machine.com == [("init", 0), ("uninit",)]
        assert machine.released.count("enumerator") == 1

    def test_com_that_never_started_is_not_stopped(self, machine):
        machine.refuses["CoInitializeEx"] = ctypes.c_int32(0x80010106).value

        with pytest.raises(SoundLost):
            loopback.LoopbackSource()

        assert machine.com == [("init", 0)]


class TestReading:
    def test_nothing_playing_is_no_packets(self, machine):
        assert loopback.LoopbackSource().read() == []

    def test_every_waiting_packet_is_read_and_handed_back(self, machine):
        source = loopback.LoopbackSource()
        machine.packets = [(2, bytes(range(16)), 0, 40_000_000), (1, b"abcdefgh", 0, 45_000_000)]

        first, second = source.read()

        assert (first.frames, first.data) == (2, bytes(range(16)))
        assert (second.frames, second.data) == (1, b"abcdefgh")
        assert machine.packets == []

    def test_a_packet_is_placed_on_pythons_own_clock(self, machine):
        # The counter reads 5 s, perf_counter 100 s: what played at 4 s on
        # the one played at 99 s on the other.
        source = loopback.LoopbackSource()
        machine.packets = [(1, bytes(8), 0, 40_000_000)]

        assert source.read()[0].at == pytest.approx(99.0)

    @pytest.mark.parametrize("flags, ticks", [(0x4, 40_000_000), (0, 0)])
    def test_one_with_no_good_time_has_only_just_played(self, machine, flags, ticks):
        source = loopback.LoopbackSource()
        machine.packets = [(480, bytes(480 * 8), flags, ticks)]

        assert source.read()[0].at == pytest.approx(99.99)

    def test_a_silent_packet_says_so_rather_than_what_is_in_it(self, machine):
        source = loopback.LoopbackSource()
        machine.packets = [(2, b"rubbish!" * 2, 0x2, 40_000_000)]

        packet, = source.read()

        assert packet.data is None and packet.frames == 2

    def test_a_buffer_that_turns_out_empty_is_not_handed_back(self, machine):
        source = loopback.LoopbackSource()
        machine.packets = [(1, None, 0, 0)]

        assert source.read() == []
        assert "ReleaseBuffer" not in machine.calls

    def test_a_device_that_went_away_is_lost_sound(self, machine):
        source = loopback.LoopbackSource()
        machine.refuses["GetNextPacketSize"] = DEVICE_INVALIDATED

        with pytest.raises(SoundLost, match="0x88890004"):
            source.read()


class TestMoving:
    def test_the_same_device_has_not_moved(self, machine):
        source = loopback.LoopbackSource()

        assert not source.moved()
        assert machine.released == ["device"]  # the one it looked at

    def test_another_default_has(self, machine):
        source = loopback.LoopbackSource()
        machine.device_name = "headphones"

        assert source.moved()

    def test_no_default_at_all_is_lost_sound(self, machine):
        source = loopback.LoopbackSource()
        machine.refuses["GetDefaultAudioEndpoint"] = NOT_FOUND

        with pytest.raises(SoundLost):
            source.moved()
