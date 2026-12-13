"""What both requests share."""

from __future__ import annotations

import errno
import os

from .. import log, platform
from ..i18n import tr

# GitHub rejects requests with no User-Agent outright.
USER_AGENT = "snipux-update-check"

OFFLINE = tr("Try again when you are online.")


def open_url(
    url: str, timeout: float, headers: dict[str, str] | None = None, data: bytes | None = None
):
    """A GET, or a POST of `data`. The licence check (`pro`) posts through
    this too, so both requests trust the same certificates."""
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        url, data=data, headers={"User-Agent": USER_AGENT, **(headers or {})}
    )
    try:
        return urllib.request.urlopen(request, timeout=timeout, context=_trust())
    except urllib.error.URLError as exc:
        if not _is_untrusted(exc):
            raise
        if not platform.current.fetch_authorities(url, USER_AGENT):
            raise
    # A new context: the first one's list was read before there was more on it.
    return urllib.request.urlopen(request, timeout=timeout, context=_trust())


def _trust():
    """What to check GitHub's certificate against.

    Python's own answer is where OpenSSL was told to look when it was built,
    and a bundle carries the OpenSSL of the machine that built it: an AppImage
    made on Ubuntu looks in a folder Arch and Fedora do not have, trusts
    nobody, and no request it makes can work. So the system's own list is
    added.
    """
    import ssl

    context = ssl.create_default_context()
    bundle = platform.current.certificate_bundle()
    if bundle is None or os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR"):
        return context
    try:
        context.load_verify_locations(bundle)
    except OSError as exc:
        log.note(f"Note: could not read the certificates in {bundle}: {exc}")
    return context


def _is_untrusted(exc: BaseException) -> bool:
    import ssl

    return isinstance(_cause(exc), ssl.SSLCertVerificationError)


def _cause(exc: BaseException):
    # `urlopen` wraps what went wrong while connecting.
    return getattr(exc, "reason", exc)


def network_errors() -> tuple[type[BaseException], ...]:
    """What a request can fail with. `HTTPException` is not an `OSError`: a
    reply cut off mid-body (`IncompleteRead`) or a garbled status line
    raises it, and letting it out kills the worker thread before it reports
    -- the tray then says "Checking for updates..." and nothing ever
    follows. (`URLError` is an `OSError`.)

    A function, and `urllib`, `http.client` and `hashlib` imported where
    they are used, because `app` imports this module at startup and
    those three cost it 19 ms of a 150 ms import -- `ssl` and `email`
    among them -- for a request made once a day, off the UI thread.
    """
    import http.client

    return (OSError, http.client.HTTPException)


def why(exc: BaseException) -> str:
    """A sentence for the user about one of `network_errors`."""
    import urllib.error

    cause = _cause(exc)
    if _is_untrusted(exc):
        return tr(
            "Snipux could not verify GitHub's security certificate ({reason}).",
            reason=cause.verify_message,
        )
    if isinstance(exc, urllib.error.HTTPError):
        return tr("GitHub answered with error {code}. Try again later.", code=exc.code)
    if getattr(cause, "errno", None) in (errno.ENOSPC, errno.EDQUOT):
        return tr("There is not enough free space for it.")
    return OFFLINE
