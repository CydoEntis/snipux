"""The page Snipux's interface runs in: from disk, with no way out.

One profile, which keeps nothing and is made with the first window: starting
Chromium takes about a second and 200 MB, and a computer that only snips never
needs it in this process (`studio` has its own).
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator

from PySide6.QtCore import QCoreApplication, Qt, QTimer, QUrl
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor,
)

from .. import log
from .dressing import PAGE

_VULKAN_DRIVERS = "VK_LOADER_DRIVERS_DISABLE"
_FROM_HERE = ("file", "qrc", "data", "blob", "devtools")

# Once the window that is opening has settled, and for how long after the last.
_SPARE_AFTER_MS = 700
_SPARE_FOR_MS = 15 * 60 * 1000

_profile: QWebEngineProfile | None = None


class _NoNetwork(QWebEngineUrlRequestInterceptor):
    """The interface asks the internet for nothing, whatever is in it."""

    def interceptRequest(self, info) -> None:
        if info.requestUrl().scheme() not in _FROM_HERE:
            info.block(True)


class EntisPage(QWebEnginePage):
    def __init__(self, profile: QWebEngineProfile):
        super().__init__(profile)
        self.setBackgroundColor(Qt.GlobalColor.transparent)
        self.load(QUrl.fromLocalFile(str(PAGE)))

    def acceptNavigationRequest(self, url, kind, is_main_frame) -> bool:
        return url.scheme() in _FROM_HERE

    def javaScriptConsoleMessage(self, level, message, line, source) -> None:
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            log.note(f"entis: {message} (line {line})")


class _Spare:
    """One page more than is on screen, with all that every window needs read
    already: the next window to open only has to be told what is in it. Never
    before Chromium runs for a window anyway, and not for ever."""

    def __init__(self) -> None:
        self._page: EntisPage | None = None
        self._is_ready = False
        self._soon = QTimer(singleShot=True, interval=_SPARE_AFTER_MS)
        self._soon.timeout.connect(self._make)
        self._over = QTimer(singleShot=True, interval=_SPARE_FOR_MS)
        self._over.timeout.connect(self.drop)

    def want(self) -> None:
        """A window is up, and somebody at work: another may follow."""
        self._over.start()
        if self._page is None:
            self._soon.start()

    def take(self) -> EntisPage | None:
        if not self._is_ready:
            # Half read, it would have missed being told whom to talk to.
            return None
        page, self._page, self._is_ready = self._page, None, False
        page.loadFinished.disconnect(self._on_loaded)
        page.renderProcessTerminated.disconnect(self.drop)
        return page

    def _make(self) -> None:
        self._page = EntisPage(_shared_profile())
        self._page.loadFinished.connect(self._on_loaded)
        self._page.renderProcessTerminated.connect(self.drop)

    def _on_loaded(self, worked: bool) -> None:
        self._is_ready = worked

    def drop(self, *_why) -> None:
        self._soon.stop()
        self._over.stop()
        page, self._page, self._is_ready = self._page, None, False
        if page is not None:
            page.deleteLater()


_spare: _Spare | None = None


def new_page() -> EntisPage:
    return (_spare and _spare.take()) or EntisPage(_shared_profile())


def keep_one_ready() -> None:
    global _spare
    if _spare is None:
        _spare = _Spare()
    _spare.want()


@contextmanager
def _without_vulkan() -> Iterator[None]:
    """On Linux, Qt starts by asking every Vulkan driver there is whether it
    works. That is half of the time Chromium takes to start; and Chromium then
    asks them again on a thread, which crashed where a window was being shown
    at the same time. Only for now: a recorder started later needs them."""
    before = os.environ.get(_VULKAN_DRIVERS)
    os.environ[_VULKAN_DRIVERS] = "*"
    try:
        yield
    finally:
        if before is None:
            del os.environ[_VULKAN_DRIVERS]
        else:
            os.environ[_VULKAN_DRIVERS] = before


def _shared_profile() -> QWebEngineProfile:
    global _profile
    if _profile is None:
        with _without_vulkan():
            _profile = QWebEngineProfile()
        _profile.setUrlRequestInterceptor(_NoNetwork(_profile))
        settings = _profile.settings()
        attribute = QWebEngineSettings.WebAttribute
        settings.setAttribute(attribute.ShowScrollBars, True)
        settings.setAttribute(attribute.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(attribute.ErrorPageEnabled, False)
        settings.setAttribute(attribute.FocusOnNavigationEnabled, False)
        QCoreApplication.instance().aboutToQuit.connect(_let_go)
    return _profile


def _let_go() -> None:
    global _profile, _spare
    if _spare is not None:
        _spare.drop()
    _spare = _profile = None
