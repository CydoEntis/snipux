"""The microphones there are to choose from, and recorders that take one
source being asked for two."""

from types import SimpleNamespace

from app_support import FakeRecordingBackend
from snipux.platform.base.sound import Microphone
from snipux.platform.linux import microphones

LISTING = """\
Source #57
\tState: RUNNING
\tName: alsa_output.analog-stereo.monitor
\tDescription: Monitor of Built-in Audio
Source #58
\tState: SUSPENDED
\tName: alsa_input.analog-stereo
\tDescription: Built-in Audio Analog Stereo
\tProperties:
\t\tdevice.description = "Built-in Audio"
Source #61
\tName: alsa_input.usb
\tDescription: USB microphone
"""


def test_every_input_and_none_of_the_monitors():
    assert microphones.parse(LISTING) == [
        Microphone("alsa_input.analog-stereo", "Built-in Audio Analog Stereo"),
        Microphone("alsa_input.usb", "USB microphone"),
    ]


def test_a_pactl_that_fails_lists_nothing():
    failing = lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout=LISTING)

    assert microphones.list_microphones(run=failing) == []


def test_without_pactl_it_says_why(monkeypatch):
    monkeypatch.setattr(microphones.shutil, "which", lambda name: None)

    assert "pactl" in microphones.unavailable_reason()


def test_a_recorder_taking_one_source_gets_the_microphone_of_both():
    backend = FakeRecordingBackend()

    backend.set_audio_source("both")

    assert backend.audio_source == "mic"
