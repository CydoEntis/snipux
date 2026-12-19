"""Building the count's address, and sending it."""

from __future__ import annotations

from typing import Callable
from urllib.parse import urlencode

from PySide6.QtCore import QObject, Signal

from snipux import __version__, log, platform
from snipux.updates.request import network_errors, open_url
from snipux.worker import start_thread

PING_URL = "https://snipux.com/api/ping"
USER_AGENT = "snipux-usage"
_TIMEOUT_SECONDS = 10


def ping_url(version: str, os_name: str, channel: str, kind: str) -> str:
    query = urlencode({"v": version, "os": os_name, "ch": channel, "k": kind})
    return f"{PING_URL}?{query}"


def this_ping_url(channel: str) -> str:
    """The address for this copy of Snipux, on `channel`."""
    return ping_url(
        __version__, platform.os_name().lower(), channel, platform.current.build_kind()
    )


def _open(url: str) -> int:
    with open_url(url, _TIMEOUT_SECONDS, {"User-Agent": USER_AGENT}) as response:
        return response.status


# What `send_ping` reaches the network with. Tests replace it: none may
# send a real request (tests/conftest.py).
default_opener: Callable[[str], int] = _open


def send_ping(url: str, opener: Callable[[str], int] | None = None) -> bool:
    """Whether snipux.com answered `url` with a 2xx. Never raises."""
    try:
        status = (opener or default_opener)(url)
    except (*network_errors(), ValueError) as exc:
        log.note(f"Note: could not count this copy of Snipux: {exc}")
        return False
    return 200 <= status < 300


class UsagePing(QObject):
    """One count, off the UI thread; `finished` says whether it arrived."""

    finished = Signal(bool)

    def __init__(self, url: str, opener: Callable[[str], int] | None = None):
        super().__init__()
        self._url = url
        self._opener = opener

    def start(self) -> None:
        start_thread(self, self._run, "snipux-usage-ping")

    def _run(self) -> None:
        self.finished.emit(send_ping(self._url, self._opener))
