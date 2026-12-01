"""Having Windows fetch a certificate authority, against a fake `wininet`."""

import ctypes
from types import SimpleNamespace

import pytest

from snipux.platform import windows

URL = "https://example/latest"


class FakeCall:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        return self.answer


class FakeWinInet:
    # Above 32 bits, where a handle passed as a plain int is cut short.
    SESSION, REPLY = 0x1_0000_0001, 0x1_0000_0002

    def __init__(self, *, session=SESSION, reply=REPLY):
        self.InternetOpenW = FakeCall(session)
        self.InternetOpenUrlW = FakeCall(reply)
        self.InternetCloseHandle = FakeCall(1)

    @property
    def closed(self):
        return [handle.value for (handle,) in self.InternetCloseHandle.calls]


@pytest.fixture
def ask(monkeypatch):
    def ask(wininet):
        monkeypatch.setattr(
            ctypes, "windll", SimpleNamespace(wininet=wininet), raising=False
        )
        return windows.WindowsPlatform().fetch_authorities(URL, "snipux")

    return ask


def test_windows_asks_for_the_same_address(ask):
    wininet = FakeWinInet()

    assert ask(wininet) is True
    session, url, *_rest = wininet.InternetOpenUrlW.calls[0]
    assert (session.value, url) == (wininet.SESSION, URL)
    assert wininet.closed == [wininet.REPLY, wininet.SESSION]


def test_handles_are_read_whole(ask):
    wininet = FakeWinInet()
    ask(wininet)

    assert wininet.InternetOpenW.restype is ctypes.c_void_p
    assert wininet.InternetOpenUrlW.restype is ctypes.c_void_p


def test_one_windows_does_not_trust_either(ask):
    wininet = FakeWinInet(reply=None)

    assert ask(wininet) is False
    assert wininet.closed == [wininet.SESSION]


def test_no_session(ask):
    wininet = FakeWinInet(session=None)

    assert ask(wininet) is False
    assert wininet.InternetOpenUrlW.calls == wininet.closed == []


def test_a_call_that_is_not_there_is_not_a_crash(ask, capsys):
    assert ask(SimpleNamespace()) is False
    assert "check a certificate" in capsys.readouterr().out
