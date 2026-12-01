"""Having Windows fetch a certificate authority it does not have yet."""

from __future__ import annotations

import ctypes

from snipux import log

# wininet.h.
_OPEN_TYPE_PRECONFIG = 0
_FLAG_RELOAD = 0x80000000
_FLAG_NO_CACHE_WRITE = 0x04000000
_FLAG_NO_COOKIES = 0x00080000
_FLAG_NO_UI = 0x00000200
_FLAGS = _FLAG_RELOAD | _FLAG_NO_CACHE_WRITE | _FLAG_NO_COOKIES | _FLAG_NO_UI


def fetch_authorities(url: str, user_agent: str) -> bool:
    """Whether Windows itself trusts `url` and wherever it redirects to.

    Windows ships with a handful of authorities and downloads each of the
    rest the first time one of its own connections meets it. Python only
    reads the ones already there, so a machine whose browser never needed
    GitHub's (Chrome, Edge and Firefox bring their own) refuses it. Windows
    asking for the same address is what puts them in the list Python reads.
    """
    try:
        return _opens(ctypes.windll.wininet, url, user_agent)
    except (AttributeError, OSError) as exc:
        log.note(f"Note: could not have Windows check a certificate: {exc}")
        return False


def _opens(wininet, url: str, user_agent: str) -> bool:
    wininet.InternetOpenW.restype = ctypes.c_void_p
    wininet.InternetOpenUrlW.restype = ctypes.c_void_p
    session = wininet.InternetOpenW(user_agent, _OPEN_TYPE_PRECONFIG, None, None, 0)
    if not session:
        return False
    # Only the headers are read: closing it drops the rest.
    reply = wininet.InternetOpenUrlW(
        ctypes.c_void_p(session), url, None, 0, _FLAGS, None
    )
    if reply:
        wininet.InternetCloseHandle(ctypes.c_void_p(reply))
    wininet.InternetCloseHandle(ctypes.c_void_p(session))
    return bool(reply)
