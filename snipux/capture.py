"""Capture-backend interface and the frozen-frame `Frame` type.

Per CLAUDE.md's one architectural rule, the entire virtual desktop is
captured in a single shot and everything downstream (selection, cropping,
annotation) operates on that frozen frame rather than asking the compositor
for pixels again. This module holds the `Frame` type and the
`CaptureBackend`/`BackendRegistry` abstraction that later, platform-specific
tickets register real backends into. No real backend lives here yet.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import uuid
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from PyQt6.QtCore import QPointF, QRect, QRectF, QSizeF, QUrl
from PyQt6.QtGui import QGuiApplication, QImage, QPainter

from snipux import log, platform


def _jeepney():
    """The jeepney module, imported the first time D-Bus is actually used.

    Not at the top of the file: this module is imported on every platform
    and jeepney speaks a bus only Linux has, so Windows paid for the import
    (5-6ms measured, more with its blocking I/O) at every start and never
    called it.
    """
    import jeepney

    return jeepney


def open_dbus_connection(bus: str = "SESSION"):
    """jeepney's blocking `open_dbus_connection`, imported on first use for
    the reason `_jeepney()` gives.

    A function of this module's own, rather than the import it used to be,
    so every caller still goes through one name here -- which is the name
    the tests replace to keep a real session bus out of them.
    """
    from jeepney.io.blocking import open_dbus_connection as open_connection

    return open_connection(bus=bus)


@dataclass
class Frame:
    """A captured virtual-desktop image plus the logical geometry it covers.

    `logical_origin`/`logical_size` are in logical (unscaled) coordinates —
    the same space window managers report monitor geometry in. `image` is
    the actual captured pixels, which may be a different size than
    `logical_size` under display scaling. The ratio between them is derived
    per-axis in `crop()` rather than trusted from a reported DPI value,
    because fractional scaling setups misreport it (see CLAUDE.md).

    `screen_frames` is empty unless the screens differ in scale. One image
    holds one pixel density, so a desktop with a 150% laptop beside a 100%
    monitor cannot keep both at their own resolution in `image`: that is
    composited at the densest screen's scale (so nothing loses detail) and
    every screen's own grab, at its native resolution, is kept here as a
    `Frame` of its own logical rect. `crop()` takes from whichever one holds
    the whole rect, so a snip inside one monitor comes back as that
    monitor's real pixels rather than a resample of them, and a non-empty
    tuple is also how `overlay.open_overlay` knows no single window can
    show this frame correctly.
    """

    image: QImage
    logical_origin: QPointF
    logical_size: QSizeF
    screen_frames: "tuple[Frame, ...]" = field(default_factory=tuple)

    def crop(self, logical_rect: QRectF) -> "Frame":
        """Return a new `Frame` covering `logical_rect` of this frame.

        `logical_rect` is in the same absolute, virtual-desktop coordinate
        space as `logical_origin` — it is not re-zeroed to this frame. The
        returned `Frame`'s `logical_origin`/`logical_size` are exactly
        `logical_rect`'s top-left/size, so callers (overlay, editor) can keep
        reasoning in logical coordinates after cropping.

        Scaling uses independent x/y ratios (image pixels per logical unit
        on each axis) rather than one scalar, since nothing guarantees the
        two axes scale identically — a single shared ratio would silently
        produce wrong crops on a mixed-DPI multi-monitor setup.

        A rect that lies wholly on one of `screen_frames` is cut from that
        screen's own native image instead (see the class docstring); only a
        rect straddling screens of different scale falls back to the
        composite.

        An empty rect -- or one too thin to cover a single pixel -- comes
        back with a null image.
        """
        for screen_frame in self.screen_frames:
            screen_rect = QRectF(screen_frame.logical_origin, screen_frame.logical_size)
            if screen_rect.contains(logical_rect):
                return screen_frame.crop(logical_rect)

        scale_x = self.image.width() / self.logical_size.width()
        scale_y = self.image.height() / self.logical_size.height()

        # Translate the absolute logical rect into image-local coordinates
        # by subtracting this frame's origin *before* scaling — this is
        # what keeps a negative virtual-desktop origin (a monitor above or
        # left of the primary) correct.
        px_x = (logical_rect.x() - self.logical_origin.x()) * scale_x
        px_y = (logical_rect.y() - self.logical_origin.y()) * scale_y

        # Width/height are the *difference* of rounded edges, not an
        # independently-rounded width/height. Under fractional scaling
        # (1.25x, 1.5x — GNOME's common case) rounding width separately from
        # x can put a crop's right edge a pixel away from where the next
        # crop's left edge rounds to, so adjacent crops would fail to tile
        # exactly. Rounding both edges and subtracting keeps them consistent.
        left = round(px_x)
        top = round(px_y)
        right = round(px_x + logical_rect.width() * scale_x)
        bottom = round(px_y + logical_rect.height() * scale_y)

        pixel_rect = QRect(left, top, right - left, bottom - top)
        # Nothing selected is nothing to show. `QImage.copy` reads an empty
        # rect as "all of it" and answered with the whole desktop.
        cropped_image = QImage() if pixel_rect.isEmpty() else self.image.copy(pixel_rect)

        return Frame(
            image=cropped_image,
            logical_origin=QPointF(logical_rect.x(), logical_rect.y()),
            logical_size=QSizeF(logical_rect.width(), logical_rect.height()),
        )


class CaptureBackend(ABC):
    """A way of grabbing the virtual desktop on a particular session type."""

    @abstractmethod
    def name(self) -> str:
        """A short, human-readable identifier, e.g. 'grim' or 'qt-native'."""

    @abstractmethod
    def is_available(self) -> bool:
        """Whether this backend can plausibly run in the current session."""

    def unavailable_reason(self) -> str | None:
        """Why `is_available()` is False, or None if it is True.

        Kept as a separate accessor rather than folded into
        `is_available()` so `BackendRegistry.available()`'s filter stays a
        plain boolean check.
        """
        return None

    @abstractmethod
    def capture(self) -> Frame:
        """Grab the entire virtual desktop in a single shot."""


def _missing_backend_advice() -> str:
    """A package to suggest installing, chosen for the detected session type.

    Session type is read fresh here (rather than threaded in from the
    caller) so `CaptureError` can compute its own message from just the
    failures list. Naming a session-specific package rather than every
    known backend's matters: telling a Wayland user to install maim (an
    X11-only tool) would send them chasing a fix that can't work for them.

    Checked first, before any of that Linux-only reasoning: on Windows
    "install grim/maim via apt" is not merely unhelpful, it's advice for a
    different OS entirely. `build_windows_registry()`'s own backends gate
    themselves with `is_available()`, so this only fires there if neither
    can even be tried -- still worth a platform-appropriate message rather
    than falling through to Linux's.
    """
    if platform.is_windows():
        return "check that this build of Snipux includes Windows capture support"
    if shutil.which("pacman"):
        install = "sudo pacman -S"
    elif shutil.which("apt-get"):
        install = "sudo apt install"
    elif shutil.which("dnf"):
        install = "sudo dnf install"
    else:
        install = "install"
    session_type = detect_session_type()
    if session_type == "wayland":
        return f"install grim (e.g. `{install} grim`)"
    if session_type == "x11":
        return f"install maim (e.g. `{install} maim`)"
    return f"install grim for Wayland or maim for X11 (e.g. `{install} grim maim`)"


class CaptureError(Exception):
    """Raised by `BackendRegistry.capture()` when every backend fails.

    Carries every `(backend_name, exception)` pair collected along the way,
    not just the last one, so failures can be reported together per
    CLAUDE.md's "a capture backend that fails must not stop the next one"
    rule. `failures` is empty specifically when no backend was even
    available to try (a freshly installed machine with no capture tooling)
    — that case gets its own message rather than falling through to "all
    capture backends failed: " with nothing after the colon, since a
    fresh-install user is exactly who this message needs to be useful for.
    """

    def __init__(self, failures: list[tuple[str, Exception]]):
        self.failures = failures
        if not failures:
            super().__init__(f"no capture backend is available: {_missing_backend_advice()}")
            return
        summary = "; ".join(f"{name}: {exc}" for name, exc in failures)
        super().__init__(f"all capture backends failed: {summary}")


class BackendRegistry:
    """An ordered collection of `CaptureBackend`s, tried in order."""

    def __init__(self, backends: list[CaptureBackend] | None = None):
        self._backends = list(backends) if backends else []

    def __iter__(self):
        return iter(self._backends)

    def __len__(self) -> int:
        return len(self._backends)

    def add(self, backend: CaptureBackend) -> None:
        self._backends.append(backend)

    def available(self) -> list[CaptureBackend]:
        """Backends whose `is_available()` is True, in registration order."""
        return [b for b in self._backends if b.is_available()]

    def capture(self) -> Frame:
        """Try available backends in order; return the first successful Frame.

        A backend raising does not stop the next one from being tried. If
        every available backend fails, raises `CaptureError` carrying all
        collected failures.
        """
        failures: list[tuple[str, Exception]] = []
        for backend in self.available():
            try:
                return backend.capture()
            except Exception as exc:  # noqa: BLE001 - collected, not swallowed
                failures.append((backend.name(), exc))
        raise CaptureError(failures)


def detect_session_type() -> str:
    """Return 'wayland', 'x11', or 'unknown' based on XDG_SESSION_TYPE.

    Read at runtime, never assumed, per CLAUDE.md — the session type
    determines backend order and must reflect the environment the process
    is actually running in.
    """
    session_type = os.environ.get("XDG_SESSION_TYPE")
    if session_type == "wayland":
        return "wayland"
    if session_type == "x11":
        return "x11"
    return "unknown"


def _virtual_desktop_geometry() -> QRectF:
    """Union of every screen's logical geometry, in absolute logical coords.

    Once here, so the Qt-native and shell-out X11 backends below don't each
    recompute it.
    """
    union: QRectF | None = None
    for screen in QGuiApplication.screens():
        geometry = QRectF(screen.geometry())
        union = geometry if union is None else union.united(geometry)
    return union if union is not None else QRectF()


def _monitor_geometries() -> list[QRectF]:
    """Every screen's logical geometry, in absolute logical coordinates."""
    return [QRectF(screen.geometry()) for screen in QGuiApplication.screens()]


def _x11_shell_backend_available(binary: str) -> tuple[bool, str | None]:
    """Shared "am I usable" check for every shell-out X11 backend.

    Session type is checked before the binary so the reported reason is
    the more useful one when both would fail — e.g. on Wayland with `maim`
    installed, the reason should say "not an X11 session", not report a
    missing binary that isn't actually the blocker.
    """
    if detect_session_type() != "x11":
        return False, "not an X11 session"
    if shutil.which(binary) is None:
        return False, f"{binary} not found on PATH"
    return True, None


def _grab_all_screens_composited(ratio: float) -> Frame:
    """Grab every screen individually via `QScreen.grabWindow(0)` and
    composite them into one image at `ratio`, each placed at its own offset
    from the virtual desktop's origin.

    Shared by every Qt-native backend (X11, Windows): there is no single Qt
    call that hands back the whole virtual desktop in one shot on any
    platform, `grabWindow(0)` only ever returns that one screen's own
    pixels -- so covering every monitor means grabbing each and placing it
    by its own logical geometry, same as this used to do inline in
    `QtNativeX11Backend.capture()` before Windows needed the identical
    logic (SNX-88).

    Raises if any screen's grab comes back null -- silently painting
    nothing for that monitor would produce a frame that looks complete but
    is missing real content, which is worse than failing loudly and letting
    `BackendRegistry.capture()` move on to the next backend.
    """
    virtual_rect = _virtual_desktop_geometry()
    origin = virtual_rect.topLeft()

    image = QImage(
        round(virtual_rect.width() * ratio),
        round(virtual_rect.height() * ratio),
        QImage.Format.Format_RGB32,
    )
    image.fill(0)

    painter = QPainter(image)
    for screen in QGuiApplication.screens():
        pixmap = screen.grabWindow(0)
        if pixmap.isNull():
            painter.end()
            raise RuntimeError("qt-native: grabWindow returned an empty image for a screen")
        geometry = QRectF(screen.geometry())
        target = QRectF(
            (geometry.x() - origin.x()) * ratio,
            (geometry.y() - origin.y()) * ratio,
            geometry.width() * ratio,
            geometry.height() * ratio,
        )
        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
    # Closed before Frame() is constructed below, never left open across a
    # read of the image it painted, per CLAUDE.md.
    painter.end()

    return Frame(image=image, logical_origin=origin, logical_size=virtual_rect.size())


def _screens_differ_in_scale() -> bool:
    """Whether the screens Qt reports do not all share one devicePixelRatio
    -- the case a single composited image at one ratio cannot represent."""
    return len({screen.devicePixelRatio() for screen in QGuiApplication.screens()}) > 1


def _frame_from_screen_images(shots: "list[tuple[QRectF, QImage]]") -> Frame:
    """A `Frame` from each screen's own native-resolution image, keyed by
    that screen's absolute logical rect -- for a desktop whose screens
    differ in scale (see `Frame`'s docstring).

    The composite is drawn at the highest pixel density any screen actually
    delivered (image pixels per logical unit, measured from the images
    rather than trusted from a reported DPI), so the densest screen is
    copied 1:1 and the others are upscaled rather than any one being shrunk.
    Logical rects need not tile: Qt6 on Windows keeps each screen's native
    top-left as its logical position and only divides the size, so a 150%
    screen left of a 100% one leaves a strip of the union belonging to no
    screen. That strip stays black in the composite, and nothing shows it:
    `screen_frames` is what each monitor's overlay is cut from.
    """
    union = QRectF()
    ratio = 1.0
    for logical_rect, image in shots:
        union = logical_rect if union.isEmpty() else union.united(logical_rect)
        ratio = max(
            ratio,
            image.width() / logical_rect.width(),
            image.height() / logical_rect.height(),
        )
    origin = union.topLeft()

    composite = QImage(
        round(union.width() * ratio),
        round(union.height() * ratio),
        QImage.Format.Format_RGB32,
    )
    composite.fill(0)
    screen_frames = []
    painter = QPainter(composite)
    # Smooth: the lower-density screens are upscaled into this image, and a
    # nearest-neighbour 1.5x leaves every other row and column doubled.
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    for logical_rect, image in shots:
        target = QRectF(
            (logical_rect.x() - origin.x()) * ratio,
            (logical_rect.y() - origin.y()) * ratio,
            logical_rect.width() * ratio,
            logical_rect.height() * ratio,
        )
        painter.drawImage(target, image, QRectF(image.rect()))
        native = image.convertToFormat(QImage.Format.Format_RGB32)
        # 1.0 like every other Frame image: the scale lives in the ratio of
        # pixels to `logical_size`, never in a QImage's own devicePixelRatio,
        # which `grabWindow` sets to the screen's.
        native.setDevicePixelRatio(1.0)
        screen_frames.append(
            Frame(
                image=native,
                logical_origin=logical_rect.topLeft(),
                logical_size=logical_rect.size(),
            )
        )
    # Closed before the Frame is built, per CLAUDE.md.
    painter.end()

    return Frame(
        image=composite,
        logical_origin=origin,
        logical_size=union.size(),
        screen_frames=tuple(screen_frames),
    )


class QtNativeX11Backend(CaptureBackend):
    """Captures via Qt's own `QScreen.grabWindow` — no process spawn.

    Registered first: it costs nothing to check and spawns nothing to run,
    so it's preferred over shelling out whenever it's usable.
    """

    def name(self) -> str:
        return "qt-native"

    def is_available(self) -> bool:
        return detect_session_type() == "x11"

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "not an X11 session"

    def capture(self) -> Frame:
        # One session-wide ratio, taken from the primary screen, rather
        # than each screen's own devicePixelRatio() — Frame/crop() can only
        # represent a single scale factor for the whole image, so
        # compositing per-screen ratios would get the canvas size right
        # while silently misplacing/missizing whichever monitor doesn't
        # match. GNOME/X11 scaling is session-wide in practice anyway; true
        # per-monitor DPI on X11 would need a Frame-level model change,
        # which is out of scope here.
        ratio = QGuiApplication.primaryScreen().devicePixelRatio()
        return _grab_all_screens_composited(ratio)


class _ShellOutX11Backend(CaptureBackend):
    """Shared plumbing for capture backends that shell out to a screenshot
    tool. Subclasses only supply a name, the binary to check for, and the
    argv that writes a capture to a given path.
    """

    def __init__(self, backend_name: str, binary: str):
        self._name = backend_name
        self._binary = binary

    def name(self) -> str:
        return self._name

    def is_available(self) -> bool:
        available, _reason = _x11_shell_backend_available(self._binary)
        return available

    def unavailable_reason(self) -> str | None:
        _available, reason = _x11_shell_backend_available(self._binary)
        return reason

    def _command(self, path: str) -> list[str]:
        """The argv to run, writing the capture to `path`."""
        raise NotImplementedError

    def capture(self) -> Frame:
        # These tools capture in X-server pixel space and have no notion of
        # Qt's logical coordinate system, so the logical geometry to report
        # comes from Qt, not from the tool's own output.
        virtual_rect = _virtual_desktop_geometry()

        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.close()
        path = tmp.name
        try:
            # A missing binary here (rather than at is_available() time) is
            # a TOCTOU race, not a "can't happen" — it still raises and lets
            # BackendRegistry.capture() move on to the next backend.
            subprocess.run(self._command(path), check=True)
            image = QImage(path)
            if image.isNull():
                raise RuntimeError(f"{self._name}: produced an unreadable image")
        finally:
            os.remove(path)

        return Frame(
            image=image,
            logical_origin=virtual_rect.topLeft(),
            logical_size=virtual_rect.size(),
        )


class MaimBackend(_ShellOutX11Backend):
    """Second in priority order: a lightweight, X11-only screenshot tool."""

    def __init__(self):
        super().__init__("maim", "maim")

    def _command(self, path: str) -> list[str]:
        return ["maim", path]


class ImportBackend(_ShellOutX11Backend):
    """Third in priority order: ImageMagick's `import`."""

    def __init__(self):
        super().__init__("import", "import")

    def _command(self, path: str) -> list[str]:
        # -window root is what makes this non-interactive; plain `import`
        # waits for the user to click a target window/region.
        return ["import", "-window", "root", path]


class ScrotBackend(_ShellOutX11Backend):
    """Fourth in priority order: scrot."""

    def __init__(self):
        super().__init__("scrot", "scrot")

    def _command(self, path: str) -> list[str]:
        return ["scrot", path]


def _run_x11_query(argv: list[str]) -> "str | None":
    """stdout of one short `xprop`/`xwininfo` query, or None if it failed.

    Bounded by a timeout because it runs while a snip is opening, and a
    wedged X server should cost the Active window row, not the snip.
    """
    try:
        result = subprocess.run(
            argv, check=True, capture_output=True, text=True, timeout=2
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout


def _xprop_field(output: str, name: str) -> "str | None":
    """The value after `NAME(TYPE) =` in `xprop` output, or None when the
    window does not set it (`xprop` prints `NAME:  not found.` for that).

    Anchored on the whole name and its type, so asking for `_NET_WM_STATE`
    cannot match a line that merely contains `_NET_WM_STATE_HIDDEN`.
    """
    match = re.search(
        rf"^{re.escape(name)}\([^)]*\)\s*=\s?(.*)$", output, re.MULTILINE
    )
    return None if match is None else match.group(1)


def _xprop_extents(value: "str | None") -> "tuple[int, int, int, int]":
    """An extents property as `(left, right, top, bottom)` -- EWMH's order
    for both `_NET_FRAME_EXTENTS` and `_GTK_FRAME_EXTENTS` -- or zeros when
    the window does not set it."""
    numbers = re.findall(r"-?\d+", value or "")
    if len(numbers) != 4:
        return (0, 0, 0, 0)
    left, right, top, bottom = (int(number) for number in numbers)
    return left, right, top, bottom


def _x11_active_window() -> "tuple[str, QRectF] | None":
    """`(title, rect)` of the X11 window that has focus, or None.

    What both X11 providers answer `active_window()` with. Named by
    `_NET_ACTIVE_WINDOW` and measured with `xwininfo -id`, rather than
    looked up in either provider's window list, because neither list is
    sure to hold it under that id. Mutter reparents a window with
    server-side decorations into a frame window, so `xwininfo -root
    -children` lists the frame while `_NET_ACTIVE_WINDOW` names the client
    inside it. Measured on GNOME 46 X11: Slack's client 0x3800004 sat
    14px inside frame 0x60003a, and was in no root-children list at all.

    The client rect is then adjusted to the frame the compositor draws. It
    grows by `_NET_FRAME_EXTENTS`, the server-side title bar the client
    does not include, and shrinks by `_GTK_FRAME_EXTENTS`, the transparent
    margin a client-decorated window draws its own shadow into. Measured on
    the same desktop: Slack 0,0,37,0, Nautilus 61,61,55,67 -- a client rect
    122px wider than the window anyone sees. A maximised Brave set neither,
    and its client rect was exactly its monitor.

    X11 root coordinates, used as absolute logical coordinates exactly as
    both X11 providers use `wmctrl`'s and `xwininfo`'s numbers, so this and
    a Window-mode pick agree about which space they are in.

    None, never an exception, for anything it cannot name: a session that
    is not X11 (Xwayland would only ever know about other X11 clients), no
    `xprop` or `xwininfo`, no focused window, a window of this process, a
    minimised or unmapped window, or the desktop or a dock -- clicking the
    desktop on GNOME focuses its desktop-icons window, which covers the
    whole monitor.
    """
    if detect_session_type() != "x11":
        return None
    if shutil.which("xprop") is None or shutil.which("xwininfo") is None:
        return None

    root = _run_x11_query(["xprop", "-root", "_NET_ACTIVE_WINDOW"])
    match = re.search(r"window id # (0x[0-9a-fA-F]+)", root or "")
    if match is None or int(match.group(1), 16) == 0:
        return None
    win_id = match.group(1)

    props = _run_x11_query([
        "xprop", "-id", win_id,
        "_NET_WM_PID", "_NET_WM_STATE", "_NET_WM_WINDOW_TYPE",
        "_NET_FRAME_EXTENTS", "_GTK_FRAME_EXTENTS", "_NET_WM_NAME",
    ])
    if props is None:
        return None
    if (_xprop_field(props, "_NET_WM_PID") or "").strip() == str(os.getpid()):
        return None
    # Minimised, on GNOME, is this state and not an unmapped window: a
    # minimised Software Updater still reported `IsViewable`.
    if "_NET_WM_STATE_HIDDEN" in (_xprop_field(props, "_NET_WM_STATE") or ""):
        return None
    window_type = _xprop_field(props, "_NET_WM_WINDOW_TYPE") or ""
    if any(
        kind in window_type for kind in XwininfoWindowGeometryProvider._FURNITURE_TYPES
    ):
        return None

    info = _run_x11_query(["xwininfo", "-id", win_id])
    if info is None or not re.search(
        r"^\s*Map State:\s*IsViewable\s*$", info, re.MULTILINE
    ):
        return None
    fields = dict(re.findall(
        r"^\s*(Absolute upper-left X|Absolute upper-left Y|Width|Height):\s*(-?\d+)\s*$",
        info,
        re.MULTILINE,
    ))
    if len(fields) != 4:
        return None

    frame_left, frame_right, frame_top, frame_bottom = _xprop_extents(
        _xprop_field(props, "_NET_FRAME_EXTENTS")
    )
    shadow_left, shadow_right, shadow_top, shadow_bottom = _xprop_extents(
        _xprop_field(props, "_GTK_FRAME_EXTENTS")
    )
    rect = QRectF(
        int(fields["Absolute upper-left X"]) - frame_left + shadow_left,
        int(fields["Absolute upper-left Y"]) - frame_top + shadow_top,
        int(fields["Width"]) + frame_left + frame_right - shadow_left - shadow_right,
        int(fields["Height"]) + frame_top + frame_bottom - shadow_top - shadow_bottom,
    )
    if rect.width() <= 0 or rect.height() <= 0:
        return None

    title = _xprop_field(props, "_NET_WM_NAME") or ""
    if len(title) >= 2 and title.startswith('"') and title.endswith('"'):
        title = re.sub(r"\\(.)", r"\1", title[1:-1])
    return title, rect


class XwininfoWindowGeometryProvider:
    """Window geometry from `xwininfo`, for X11 sessions without `wmctrl`.

    Same duck-typed shape as `X11WindowGeometryProvider`, and used only when
    that one cannot run. `wmctrl` is not installed by default on Ubuntu, so
    without this fallback Window mode silently reverted to Region on a stock
    desktop -- the mode was in the menu, picking it did nothing visible, and
    the only clue was a toast. `xwininfo` ships in x11-utils, which a GNOME
    session already pulls in.

    One `xwininfo -root -children` call lists the root's direct children
    with their geometry, which is what a window picker needs. Its output is
    less curated than `wmctrl -lG`: panels, docks and 1x1 helper windows are
    in it too, so anything unmapped or implausibly small is dropped here
    rather than offered as something to capture.
    """

    _CACHE_SECONDS = 0.2
    # Below this, in either axis, a "window" is a helper or an input proxy,
    # not something a user meant to capture.
    _MIN_SIDE = 80

    # Windows that exist but are nobody's idea of a capture target. The
    # compositor's backdrop is the one that actually matters: it spans the
    # whole desktop and sits above everything, so left in the list it would
    # be the answer to every hover.
    _NOT_WINDOWS = frozenset({"mutter guard window"})

    # "     0x3400011 "snipux": ("snipux" "Snipux")  1200x800+100+50  +100+50"
    _LINE_RE = re.compile(
        r'^\s*(0x[0-9a-f]+)\s+(?:"([^"]*)")?.*?'
        r"\s(\d+)x(\d+)\+(-?\d+)\+(-?\d+)\s+\+(-?\d+)\+(-?\d+)\s*$"
    )

    def __init__(self):
        self._cache: list[tuple[str, QRectF]] | None = None
        self._cache_time: float | None = None
        # id -> is-it-furniture. A window's type never changes, so this is
        # answered once per window rather than once per pointer move.
        self._furniture_cache: dict[str, bool] = {}

    def is_available(self) -> bool:
        return detect_session_type() == "x11" and shutil.which("xwininfo") is not None

    def list_windows(self) -> list[tuple[str, QRectF]]:
        now = time.monotonic()
        if (
            self._cache is not None
            and self._cache_time is not None
            and now - self._cache_time < self._CACHE_SECONDS
        ):
            return self._cache
        windows = self._list_windows_uncached()
        self._cache = windows
        self._cache_time = now
        return windows

    # EWMH window types that are furniture rather than something anyone
    # meant to capture. The desktop is the one that matters here: GNOME's
    # is a real managed window, one per monitor, covering its whole monitor
    # *including* the shell bar -- so hovering empty desktop offered "the
    # entire monitor, top bar included" as a window to record.
    _FURNITURE_TYPES = ("_NET_WM_WINDOW_TYPE_DESKTOP", "_NET_WM_WINDOW_TYPE_DOCK")

    def _is_furniture(self, win_id: str) -> bool:
        """Whether `win_id` is a desktop or a dock, per `_NET_WM_WINDOW_TYPE`.

        Cached per window id for the life of this provider rather than
        re-asked on every refresh: a window's *type* does not change, and
        `list_windows()` is called on every pointer move in Window mode, so
        an uncached `xprop` per window would be a dozen subprocesses a
        frame.

        Not gated on the window's size, which is what the first attempt at
        this did -- "only ask about windows big enough to be a desktop"
        compares against `QGuiApplication.screens()`, and under
        `QT_QPA_PLATFORM=offscreen` that is a single fake 800x800 screen.
        The guard silently never matched, so the filter it guarded never
        ran, and the check that proved it worked was run offscreen too.
        """
        cached = self._furniture_cache.get(win_id)
        if cached is not None:
            return cached
        answer = self._query_is_furniture(win_id)
        self._furniture_cache[win_id] = answer
        return answer

    @classmethod
    def _query_is_furniture(cls, win_id: str) -> bool:
        if shutil.which("xprop") is None:
            return False
        try:
            result = subprocess.run(
                ["xprop", "-id", win_id, "_NET_WM_WINDOW_TYPE"],
                check=True, capture_output=True, text=True, timeout=2,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return any(kind in result.stdout for kind in cls._FURNITURE_TYPES)

    @staticmethod
    def _managed_window_ids() -> set[str] | None:
        """Window ids the window manager considers *applications*, from
        EWMH's `_NET_CLIENT_LIST`, or None if it cannot be read.

        `xwininfo -root -children` lists every direct child of the root,
        which is a far wider net than "windows a user might capture": on a
        stock GNOME desktop it returns the three `Desktop Icons` windows
        (one per monitor, each covering its whole monitor -- so hovering
        empty desktop offered the desktop itself, top bar included), 200x200
        helper windows named after their app, and windows that are not
        currently on screen at all. Reported as "why is it showing this
        region as a window? its not a window".

        None, not an empty set, when the property is missing: a window
        manager that does not publish it is not one where every window is
        unmanaged, so the caller keeps its own weaker filtering rather than
        concluding there is nothing to pick.
        """
        if shutil.which("xprop") is None:
            return None
        try:
            result = subprocess.run(
                ["xprop", "-root", "_NET_CLIENT_LIST"],
                check=True, capture_output=True, text=True, timeout=2,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        ids = set(re.findall(r"0x[0-9a-f]+", result.stdout))
        # Normalised: xprop pads to 0x0240011e where xwininfo prints
        # 0x240011e, and comparing the two spellings finds nothing at all.
        found = {f"0x{int(value, 16):x}" for value in ids}
        return found or None

    def _list_windows_uncached(self) -> list[tuple[str, QRectF]]:
        if shutil.which("xwininfo") is None:
            return []
        try:
            # timeout, for the reason the wmctrl query above gives: this is
            # the same hover path on the same thread.
            result = subprocess.run(
                ["xwininfo", "-root", "-children"],
                check=True, capture_output=True, text=True, timeout=2,
            )
        except (OSError, subprocess.SubprocessError):
            return []

        desktop = _virtual_desktop_geometry()
        managed = self._managed_window_ids()
        windows: list[tuple[str, QRectF]] = []
        for line in result.stdout.splitlines():
            match = self._LINE_RE.match(line)
            if match is None:
                continue
            win_id, title, width, height, _x, _y, abs_x, abs_y = match.groups()
            if managed is not None:
                normalised = f"0x{int(win_id, 16):x}"
                if normalised not in managed:
                    continue
            try:
                rect = QRectF(float(abs_x), float(abs_y), float(width), float(height))
            except ValueError:
                continue
            if rect.width() < self._MIN_SIDE or rect.height() < self._MIN_SIDE:
                continue
            if (title or "") in self._NOT_WINDOWS:
                continue
            # A window the exact size of the whole virtual desktop is the
            # compositor's own backdrop, not something anybody meant to
            # capture -- and offered as a pick it would swallow every real
            # window behind it, since it is on top of all of them.
            if rect.contains(desktop) or rect == desktop:
                continue
            if self._is_furniture(win_id):
                continue
            windows.append((title or "", rect))
        # Reversed: xwininfo lists children bottom-of-stack first, and
        # `window_at` takes the first match, which must be the topmost.
        windows.reverse()
        return windows

    def window_at(self, point: QPointF) -> QRectF | None:
        for _title, rect in self.list_windows():
            if rect.contains(point):
                return rect
        return None

    def window_named_at(self, point: QPointF):
        """`(title, rect)` for the window under `point` -- the hover
        preview names what it is about to take.
        """
        for title, rect in self.list_windows():
            if rect.contains(point):
                return title, rect
        return None

    def browser_viewport(self) -> "tuple[str, QRectF] | None":
        """None, for `X11WindowGeometryProvider.browser_viewport`'s reasons:
        `xwininfo` reports whole windows too, and this class duck-types the
        ABC the same way, so that default is not inherited here either.
        """
        return None

    def active_window(self) -> "tuple[str, QRectF] | None":
        """The focused window, from `_x11_active_window`. Spelled out for
        `browser_viewport`'s reason: the ABC's default never reaches a class
        that duck-types it.
        """
        return _x11_active_window()


class HyprlandWindowGeometryProvider:
    """Window geometry from Hyprland's IPC on its Wayland session."""

    _CACHE_SECONDS = 0.2

    # One snip builds an overlay per screen and each asked for the active
    # window -- three identical `hyprctl activewindow` spawns. They all run
    # within a few tens of milliseconds, before snipux is on screen, so one
    # answer is shared for a moment; the next snip is seconds away.
    _ACTIVE_CACHE_SECONDS = 0.25

    def __init__(self):
        self._cache: list[tuple[str, QRectF]] | None = None
        self._cache_time: float | None = None
        self._active_cache: tuple[float, object] | None = None

    def is_available(self) -> bool:
        desktops = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
        return (
            detect_session_type() == "wayland"
            and ("hyprland" in desktops or bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")))
            and shutil.which("hyprctl") is not None
        )

    @staticmethod
    def _query(command: str):
        try:
            result = subprocess.run(
                ["hyprctl", command, "-j"],
                check=True,
                capture_output=True,
                text=True,
                timeout=2,
            )
            return json.loads(result.stdout)
        except (OSError, ValueError, TypeError, subprocess.SubprocessError):
            return None

    @staticmethod
    def _entry(entry) -> tuple[str, QRectF] | None:
        try:
            if (
                not entry.get("mapped", True)
                or entry.get("hidden", False)
                or entry.get("visible") is False
                or entry.get("class") in {"snipux", "org.omarchy.screensaver"}
            ):
                return None
            x, y = entry["at"]
            width, height = entry["size"]
            if width <= 0 or height <= 0:
                return None
            return str(entry.get("title") or entry.get("class") or "Window"), QRectF(
                float(x), float(y), float(width), float(height)
            )
        except (KeyError, TypeError, ValueError):
            return None

    def list_windows(self) -> list[tuple[str, QRectF]]:
        now = time.monotonic()
        if (
            self._cache is not None
            and self._cache_time is not None
            and now - self._cache_time < self._CACHE_SECONDS
        ):
            return self._cache
        entries = self._query("clients")
        windows = [] if not isinstance(entries, list) else [
            found
            for entry in sorted(entries, key=lambda item: item.get("focusHistoryID", 999999))
            if (found := self._entry(entry)) is not None
        ]
        self._cache = windows
        self._cache_time = now
        return windows

    def window_at(self, point: QPointF) -> QRectF | None:
        found = self.window_named_at(point)
        return None if found is None else found[1]

    def window_named_at(self, point: QPointF):
        for title, rect in self.list_windows():
            if rect.contains(point):
                return title, rect
        return None

    def active_window(self) -> "tuple[str, QRectF] | None":
        now = time.monotonic()
        if (
            self._active_cache is not None
            and now - self._active_cache[0] < self._ACTIVE_CACHE_SECONDS
        ):
            return self._active_cache[1]
        entry = self._query("activewindow")
        found = self._entry(entry) if isinstance(entry, dict) and entry else None
        self._active_cache = (now, found)
        return found

    def browser_viewport(self) -> "tuple[str, QRectF] | None":
        return None


class X11WindowGeometryProvider:
    """Real per-window geometry source for X11's window-selection mode.

    Duck-types `overlay.GeometryProvider`'s shape (`is_available()`,
    `window_at()`) without importing it, since `overlay.py` already imports
    `Frame` from this module and importing back would create a cycle.
    """

    # overlay.py's window mode calls window_at() from mouseMoveEvent, i.e.
    # at mouse-move frequency (easily 100+/s) while the user hovers looking
    # for a window to click. Re-running `wmctrl` that often would make the
    # hover-highlight stutter behind the cursor, so results are cached for
    # a short interval instead of shelling out on every call. The window
    # list changing (opened/closed/moved) mid-hover a few hundred
    # milliseconds late is not something a user can perceive; a stale
    # cursor is.
    _CACHE_SECONDS = 0.2

    def __init__(self):
        self._cache: list[tuple[str, QRectF]] | None = None
        self._cache_time: float | None = None

    def list_windows(self) -> list[tuple[str, QRectF]]:
        """(title, absolute logical rect) for every on-screen window.

        One shelled-out `wmctrl -lG` call, not one process per window —
        and not one process per call either, thanks to the short-lived
        cache described above. Returns `[]` — not an exception — when
        `wmctrl` is missing or fails, consistent with CLAUDE.md's "a
        backend that fails must not stop the next one" applied to this
        provider too.
        """
        now = time.monotonic()
        if (
            self._cache is not None
            and self._cache_time is not None
            and now - self._cache_time < self._CACHE_SECONDS
        ):
            return self._cache

        windows = self._list_windows_uncached()
        self._cache = windows
        self._cache_time = now
        return windows

    def _list_windows_uncached(self) -> list[tuple[str, QRectF]]:
        if shutil.which("wmctrl") is None:
            return []
        try:
            # timeout, like every other X11 query in this file: this runs
            # from mouseMoveEvent while Window mode is armed, on the UI
            # thread, on every cache miss -- so an X server that stops
            # answering wedges the pointer mid-drag rather than simply
            # finding no windows. TimeoutExpired is a SubprocessError, so
            # the existing except already reads as "no windows here".
            result = subprocess.run(
                ["wmctrl", "-lG"],
                check=True, capture_output=True, text=True, timeout=2,
            )
        except (OSError, subprocess.SubprocessError):
            return []

        windows = []
        for line in result.stdout.splitlines():
            # Columns: id desktop x y width height host title... — capped
            # split count so a title containing spaces survives intact
            # instead of being chopped into extra fields.
            fields = line.split(None, 7)
            if len(fields) < 8:
                continue
            _win_id, _desktop, x, y, width, height, _host, title = fields
            try:
                rect = QRectF(float(x), float(y), float(width), float(height))
            except ValueError:
                continue
            windows.append((title, rect))
        return windows

    def is_available(self) -> bool:
        # Mirrors CaptureBackend.is_available()'s shape intentionally, per
        # overlay.GeometryProvider's docstring.
        return detect_session_type() == "x11" and shutil.which("wmctrl") is not None

    def window_at(self, point: QPointF) -> QRectF | None:
        # wmctrl -lG's output order isn't a guaranteed stacking order, so
        # this is "first match", not "topmost match" — a real limitation,
        # not a silent claim of correctness it can't back up.
        for _title, rect in self.list_windows():
            if rect.contains(point):
                return rect
        return None

    def window_named_at(self, point: QPointF):
        """`(title, rect)` for the window under `point` -- the hover
        preview names what it is about to take.
        """
        for title, rect in self.list_windows():
            if rect.contains(point):
                return title, rect
        return None

    def browser_viewport(self) -> "tuple[str, QRectF] | None":
        """No browser page an X11 window list can point at.

        Spelled out rather than inherited, for the reason `window_named_at`
        above is: this duck-types `overlay.GeometryProvider` instead of
        subclassing it, so that ABC's None default never arrives. It is not
        cosmetic -- `OverlayWindow.__init__` calls this unconditionally on
        every capture, so without it every snip on X11 dies with
        AttributeError before the overlay is ever shown.

        None is the honest answer as well as the safe one. `wmctrl` reports
        whole windows, and the viewport is a window minus its tab strip and
        toolbars -- nothing in that output says where the chrome stops.
        Only the Windows provider can answer this (SNX-1). Browser mode
        greys itself out here, which is exactly what
        `GeometryProvider.browser_viewport` documents for a provider that
        cannot tell.
        """
        return None

    def active_window(self) -> "tuple[str, QRectF] | None":
        """The focused window, from `_x11_active_window` rather than from
        `wmctrl -lG`. `wmctrl` reports the client window, which leaves out
        a server-side title bar and keeps a client-drawn shadow, and this
        mode promises the frame as the compositor draws it.
        """
        return _x11_active_window()


def build_x11_registry() -> BackendRegistry:
    """The real X11 `BackendRegistry`: qt-native, maim, import, scrot."""
    registry = BackendRegistry()
    registry.add(QtNativeX11Backend())
    registry.add(MaimBackend())
    registry.add(ImportBackend())
    registry.add(ScrotBackend())
    return registry


def _wayland_shell_backend_available(binary: str) -> tuple[bool, str | None]:
    """Wayland counterpart of `_x11_shell_backend_available`.

    Kept as its own function rather than generalized across session types —
    Wayland's shell-out backend (grim) has different flags/output-selection
    needs than the X11 tools, and CLAUDE.md scopes platform differences to
    stay confined within this file, not necessarily into one shared helper.
    """
    if detect_session_type() != "wayland":
        return False, "not a Wayland session"
    if shutil.which(binary) is None:
        return False, f"{binary} not found on PATH"
    return True, None


class GrimBackend(CaptureBackend):
    """First in priority order: grim, the wlroots screenshot utility.

    Run with no `-o`/`-g` it stitches every output into one image, which is
    exactly the "whole virtual desktop in one shot" contract `Frame`
    expects — logical geometry still comes from `_virtual_desktop_geometry()`
    rather than grim's own output, since grim has no notion of Qt's logical
    coordinate space, same reason `_ShellOutX11Backend` does that.
    """

    def name(self) -> str:
        return "grim"

    def is_available(self) -> bool:
        available, _reason = _wayland_shell_backend_available("grim")
        return available

    def unavailable_reason(self) -> str | None:
        _available, reason = _wayland_shell_backend_available("grim")
        return reason

    def __init__(self) -> None:
        # Screen layouts whose per-output grab did not come back usable, so
        # each one costs a failed attempt once rather than on every snip.
        self._per_output_refused: set[tuple] = set()

    def capture(self) -> Frame:
        virtual_rect = _virtual_desktop_geometry()

        image = self._capture_per_output(virtual_rect)
        if image is None:
            # Raw PPM straight down a pipe: this frame only lives long
            # enough to be decoded, so any compression or temp file is pure
            # delay. Measured on a 6400x1440 Omarchy desktop: grim writing a
            # level-0 PNG and Qt reading it back took ~117ms; PPM over stdout
            # took ~80ms, with identical pixels and no 37MB file written and
            # deleted per snip. Final user-facing saves still use
            # output.save_image's encoder.
            result = subprocess.run(
                ["grim", "-t", "ppm", "-"], check=True, capture_output=True
            )
            image = QImage.fromData(result.stdout, "PPM")
            if image.isNull():
                raise RuntimeError("grim: produced an unreadable image")

        return Frame(
            image=image,
            logical_origin=virtual_rect.topLeft(),
            logical_size=virtual_rect.size(),
        )

    # Long enough for a compositor under load; a grim that has not answered
    # by then is not going to, and the single grab below gets its turn.
    _PER_OUTPUT_TIMEOUT_S = 5

    def _capture_per_output(self, virtual_rect: QRectF) -> QImage | None:
        """Every output grabbed by its own grim, all at once, laid out into
        one virtual-desktop image (physical pixels) -- or None, and the
        caller takes the single grab.

        One grim for the whole desktop asks for each output in turn and
        then composites and writes them through one pipe: ~80-90ms for
        three monitors (6400x1440) on Omarchy. One grim per output, started
        together, took ~45ms for the same pixels, and laying them out here
        ~10ms more. It is still the one grab, up front, before any
        interaction: the outputs are requested within a millisecond of each
        other rather than in a single compositor request.

        Only where the outputs can be laid out without guessing: at least
        two screens, each with a name the compositor knows, and images whose
        size is the screen's logical size times one ratio shared by all of
        them. Anything else -- a mixed-scale desk, a name grim does not
        recognise, one failed process -- is refused for that layout and
        remembered, so it is not attempted again on the next snip.
        """
        screens = QGuiApplication.screens()
        names = [str(getattr(screen, "name", lambda: "")() or "") for screen in screens]
        if len(screens) < 2 or not all(names) or len(set(names)) != len(names):
            return None
        geometries = [QRectF(screen.geometry()) for screen in screens]
        layout = tuple(
            (name, g.x(), g.y(), g.width(), g.height())
            for name, g in zip(names, geometries)
        )
        if layout in self._per_output_refused:
            return None

        images: list[QImage | None] = [None] * len(names)
        processes = []
        try:
            for name in names:
                processes.append(
                    subprocess.Popen(
                        ["grim", "-t", "ppm", "-o", name, "-"],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                    )
                )

            def read(index: int) -> None:
                # Each pipe is drained on its own thread: three 6-11MB
                # images do not fit in a pipe buffer, and reading them in
                # turn would stall the other two grims mid-write.
                try:
                    data, _ = processes[index].communicate(
                        timeout=self._PER_OUTPUT_TIMEOUT_S
                    )
                except (OSError, subprocess.SubprocessError):
                    return
                if processes[index].returncode == 0:
                    decoded = QImage.fromData(data, "PPM")
                    if not decoded.isNull():
                        images[index] = decoded

            readers = [
                threading.Thread(target=read, args=(index,), daemon=True)
                for index in range(len(processes))
            ]
            for reader in readers:
                reader.start()
            for reader in readers:
                reader.join()
        except OSError:
            images = [None] * len(names)
        finally:
            for process in processes:
                if process.poll() is None:
                    process.kill()
                    process.wait()

        composed = self._lay_out(images, geometries, virtual_rect)
        if composed is None:
            self._per_output_refused.add(layout)
        return composed

    @staticmethod
    def _lay_out(
        images: "list[QImage | None]", geometries: list[QRectF], virtual_rect: QRectF
    ) -> QImage | None:
        """`images` (physical pixels, one per screen) placed at their
        screens' `geometries` (logical, absolute) inside one image covering
        `virtual_rect`. None unless every image is its screen's logical size
        times the same ratio."""
        if any(image is None for image in images) or not images:
            return None
        ratio = images[0].width() / geometries[0].width()
        for image, geometry in zip(images, geometries):
            if (
                abs(image.width() - geometry.width() * ratio) > 1
                or abs(image.height() - geometry.height() * ratio) > 1
            ):
                return None
        composed = QImage(
            round(virtual_rect.width() * ratio),
            round(virtual_rect.height() * ratio),
            QImage.Format.Format_RGB32,
        )
        # Black where no monitor is, as grim's own composite has it.
        composed.fill(0xFF000000)
        painter = QPainter(composed)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        for image, geometry in zip(images, geometries):
            painter.drawImage(
                QPointF(
                    round((geometry.x() - virtual_rect.x()) * ratio),
                    round((geometry.y() - virtual_rect.y()) * ratio),
                ),
                image,
            )
        painter.end()
        return composed


class PortalScreenshotBackend(CaptureBackend):
    """Second in priority order: xdg-desktop-portal's Screenshot method,
    over the session bus via jeepney.

    The portal's request/response handshake has a documented failure mode:
    if the client sends the `Screenshot` call and only afterwards starts
    listening for the `Request` object's `Response` signal, a fast-replying
    portal's response can arrive in the gap and be missed forever. Avoiding
    that is the entire reason `capture()` below computes the request path
    and subscribes to it (`_subscribe`) *before* sending the request
    (`_send_request`), rather than the more obvious "call, then wait for
    reply" shape.
    """

    _BUS_NAME = "org.freedesktop.portal.Desktop"
    _OBJECT_PATH = "/org/freedesktop/portal/desktop"
    _INTERFACE = "org.freedesktop.portal.Screenshot"
    _REQUEST_INTERFACE = "org.freedesktop.portal.Request"
    _RESPONSE_TIMEOUT_SECONDS = 30

    def name(self) -> str:
        return "portal"

    def is_available(self) -> bool:
        # No D-Bus round-trip here: opening a connection isn't free, and
        # is_available() is called by BackendRegistry.available() on every
        # capture() attempt across the whole registry, not just this one.
        return detect_session_type() == "wayland"

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "not a Wayland session"

    def _new_handle_token(self) -> str:
        # Must be unique per request: reusing a token would collide with
        # the Request object path of an earlier, possibly still-pending
        # call from this same connection.
        return f"snipux_{uuid.uuid4().hex}"

    def _request_path(self, unique_name: str, handle_token: str) -> str:
        # Per the xdg-desktop-portal spec, the Request object path is
        # deterministic from the caller's unique bus name (':1.23' becomes
        # '1_23') and the handle_token passed in the call's options — known
        # before the call is sent, not extracted from its reply. That's
        # what makes subscribing-before-sending possible at all.
        sender = unique_name.lstrip(":").replace(".", "_")
        return f"/org/freedesktop/portal/desktop/request/{sender}/{handle_token}"

    def _subscribe(self, connection, request_path: str):
        """Start listening for `request_path`'s `Response` signal.

        Split out from `capture()` so a test can assert this runs strictly
        before `_send_request()` — the ordering the portal's documented
        failure mode depends on.
        """
        rule = _jeepney().MatchRule(
            type="signal",
            interface=self._REQUEST_INTERFACE,
            member="Response",
            path=request_path,
        )
        return connection.filter(rule)

    def _send_request(self, connection, handle_token: str) -> None:
        """Send the `Screenshot` method call. Must run after `_subscribe`."""
        portal = _jeepney().DBusAddress(
            self._OBJECT_PATH, bus_name=self._BUS_NAME, interface=self._INTERFACE
        )
        message = _jeepney().new_method_call(
            portal,
            "Screenshot",
            "sa{sv}",
            (
                "",
                {
                    "handle_token": ("s", handle_token),
                    # A process the keybinding just spawned (see SNX-67) has
                    # no window yet, so it has no parent to hand the portal
                    # for a *modal* dialog — and with `modal` left at the
                    # spec's default of true, GNOME's portal backend refuses
                    # the request outright rather than show an unparented
                    # modal one, with no dialog ever appearing on screen. A
                    # long-lived resident instance can go on to open windows
                    # of its own, so it doesn't hit this; a freshly spawned
                    # one asking for its very first frame does. Asking for a
                    # non-modal dialog is what lets GNOME show it regardless
                    # of whether the caller has a window at all.
                    "modal": ("b", False),
                    # Explicit, not just relying on the spec default of
                    # false: we always want the whole frozen frame handed
                    # back untouched, never a picker that lets the user crop
                    # before we ever see pixels — that would bypass "select
                    # in our own overlay" from CLAUDE.md's one architectural
                    # rule.
                    "interactive": ("b", False),
                },
            ),
        )
        connection.send(message)

    def capture(self) -> Frame:
        virtual_rect = _virtual_desktop_geometry()

        connection = open_dbus_connection(bus="SESSION")
        try:
            handle_token = self._new_handle_token()
            request_path = self._request_path(connection.unique_name, handle_token)

            # Subscribe before sending — see the class docstring. This
            # ordering, not the D-Bus plumbing around it, is the point of
            # this backend.
            filter_handle = self._subscribe(connection, request_path)
            # Wall time, the clock file times are in: anything older than
            # this was not made for this request.
            asked_at = time.time()
            try:
                self._send_request(connection, handle_token)
                response = connection.recv_until_filtered(
                    filter_handle.queue, timeout=self._RESPONSE_TIMEOUT_SECONDS
                )
            finally:
                filter_handle.close()

            response_code, results = response.body
            if response_code == 1:
                # The user was shown the permission/picker dialog and
                # dismissed it — retrying with the same action is exactly
                # the right next step, so say that rather than the generic
                # "did not succeed".
                raise RuntimeError(
                    "portal: screenshot request was cancelled — press the "
                    "shortcut again and approve the permission prompt"
                )
            if response_code != 0:
                # 2 is "other error", and on GNOME it is far more often a
                # refused or unanswered permission prompt than a missing
                # portal: xdg-desktop-portal asks once before an app's first
                # silent screenshot and gives up on the prompt after 25s
                # (measured, GNOME 46), answering 2 either way. Both causes
                # are named. `results` has no "uri" to read, so this must
                # raise here rather than letting a bare KeyError stand in.
                raise RuntimeError(
                    f"portal: screenshot refused (response code {response_code}) "
                    "— if GNOME asked whether Snipux may take screenshots, allow "
                    "it and try again; otherwise check that xdg-desktop-portal and "
                    "a backend such as xdg-desktop-portal-gnome are installed"
                )
            uri = results["uri"][1]
            image_path = QUrl(uri).toLocalFile()
            image = QImage(image_path)
            if image.isNull():
                raise RuntimeError("portal: produced an unreadable image")
            self._delete_own_screenshot(image_path, asked_at)
        finally:
            connection.close()

        return Frame(
            image=image,
            logical_origin=virtual_rect.topLeft(),
            logical_size=virtual_rect.size(),
        )


    # How much older than the request the portal's file may look and still
    # be its own: FAT and exFAT round file times to two seconds.
    _FILE_TIME_SLACK_SECONDS = 2.0

    @classmethod
    def _delete_own_screenshot(cls, path: str, asked_at: float) -> None:
        """Remove the file the portal wrote for the request made at
        `asked_at`, now that its pixels are held.

        The portal hands back a file and leaves it: GNOME's goes into the
        Pictures folder, so every snip left a full-desktop screenshot there
        that nobody asked for and nobody could have redacted. Only a plain
        file made for this request goes. Anything else -- a link, a folder,
        a picture that was already there -- is not ours, and a file that
        cannot be removed is no reason to lose the capture.
        """
        try:
            found = os.lstat(path)
            if (
                stat.S_ISREG(found.st_mode)
                and found.st_mtime >= asked_at - cls._FILE_TIME_SLACK_SECONDS
            ):
                os.remove(path)
        except (OSError, ValueError) as exc:
            log.note(f"Note: could not remove the portal's own screenshot: {exc}")


class GnomeShellHelperBackend(CaptureBackend):
    """Third and last-resort fallback: GNOME Shell's own D-Bus screenshot
    method, `org.gnome.Shell.Screenshot`.

    Unlike the portal, this is a single synchronous method call with no
    request/response-signal handshake, so no subscribe-before-send concern
    applies here. Unlike the portal (which owns wherever it saves its
    screenshot and hands back a URI we merely read), we supply `filename`
    to this call ourselves — same as every `_ShellOutX11Backend` subclass
    creating its own tempfile before shelling out — so it gets the same
    tempfile/`finally`-cleanup treatment.
    """

    # (bus name, object path, interface): where Shell has answered
    # Screenshot, newest first. GNOME 41 gave it a bus name of its own and
    # started refusing any caller not on its allowlist -- measured on
    # GNOME 46: "AccessDenied: Screenshot is not allowed" there, and "No
    # such method" at the address this used to call. So on a current GNOME
    # this backend reports why it cannot help, and the portal is the route;
    # it still works where Shell is old enough to answer anyone.
    _ADDRESSES = (
        ("org.gnome.Shell.Screenshot", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot"),
        ("org.gnome.Shell", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot"),
    )

    def name(self) -> str:
        return "gnome-shell-helper"

    def is_available(self) -> bool:
        return self._availability() is None

    def unavailable_reason(self) -> str | None:
        return self._availability()

    def _availability(self) -> str | None:
        if detect_session_type() != "wayland":
            return "not a Wayland session"
        try:
            connection = open_dbus_connection(bus="SESSION")
        except Exception as exc:  # noqa: BLE001 - availability is reported
            return f"cannot reach the session bus: {type(exc).__name__}: {exc}"
        try:
            dbus = _jeepney().DBusAddress(
                "/org/freedesktop/DBus",
                bus_name="org.freedesktop.DBus",
                interface="org.freedesktop.DBus",
            )
            reply = connection.send_and_get_reply(
                _jeepney().new_method_call(dbus, "NameHasOwner", "s", ("org.gnome.Shell",))
            )
            if reply.header.message_type is _jeepney().MessageType.error:
                body = reply.body or ("unspecified D-Bus error",)
                return f"cannot query GNOME Shell: {body[0]}"
            (owned,) = reply.body
            return None if owned else "GNOME Shell is not running on the session bus"
        except Exception as exc:  # noqa: BLE001 - availability is reported
            return f"cannot query GNOME Shell: {type(exc).__name__}: {exc}"
        finally:
            connection.close()

    def capture(self) -> Frame:
        virtual_rect = _virtual_desktop_geometry()

        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.close()
        path = tmp.name
        try:
            filename = self._screenshot(path)
            image = QImage(filename)
            if image.isNull():
                raise RuntimeError("gnome-shell-helper: produced an unreadable image")
        finally:
            os.remove(path)

        return Frame(
            image=image,
            logical_origin=virtual_rect.topLeft(),
            logical_size=virtual_rect.size(),
        )

    def _screenshot(self, path: str) -> str:
        """Ask each of `_ADDRESSES` in turn for a screenshot at `path`, and
        return the file Shell wrote; raise with every answer if none did.

        jeepney hands an error back as a reply rather than raising it, and
        an error's body is one string where a success is two values -- so it
        is checked for first. Unpacking one as the other is how "Screenshot
        is not allowed" surfaced as "not enough values to unpack".
        """
        answers = []
        connection = open_dbus_connection(bus="SESSION")
        try:
            for bus_name, object_path, interface in self._ADDRESSES:
                shell = _jeepney().DBusAddress(object_path, bus_name=bus_name, interface=interface)
                reply = connection.send_and_get_reply(
                    _jeepney().new_method_call(shell, "Screenshot", "bbs", (False, False, path))
                )
                if reply.header.message_type is _jeepney().MessageType.error:
                    body = reply.body or ("unspecified D-Bus error",)
                    answers.append(f"{bus_name}: {body[0]}")
                    continue
                success, filename = reply.body
                if success:
                    return filename
                answers.append(f"{bus_name}: Screenshot() reported failure")
        finally:
            connection.close()
        raise RuntimeError("gnome-shell-helper: " + "; ".join(answers))


def build_wayland_registry() -> BackendRegistry:
    """The real Wayland `BackendRegistry`: grim, portal, gnome-shell-helper."""
    registry = BackendRegistry()
    registry.add(GrimBackend())
    registry.add(PortalScreenshotBackend())
    registry.add(GnomeShellHelperBackend())
    return registry


def build_linux_registry() -> BackendRegistry:
    """The real Linux `BackendRegistry`, chosen by `detect_session_type()`.

    Wayland gets `build_wayland_registry()`, X11 gets `build_x11_registry()`,
    and an unrecognised session type gets both, concatenated -- every
    backend already gates itself with its own `is_available()`, so offering
    both lets whatever is actually installed be found instead of failing
    outright because the session type couldn't be determined. This is what
    `platform.linux.LinuxPlatform.build_capture_registry()` (SNX-86) calls;
    it used to be `app.build_default_registry()`'s own logic before that
    choice moved behind the platform seam.
    """
    session_type = detect_session_type()
    if session_type == "wayland":
        return build_wayland_registry()
    if session_type == "x11":
        return build_x11_registry()

    registry = BackendRegistry()
    for backend in build_wayland_registry():
        registry.add(backend)
    for backend in build_x11_registry():
        registry.add(backend)
    return registry


class QtNativeWindowsBackend(CaptureBackend):
    """Captures via Qt's own `QScreen.grabWindow`, composited across every
    screen by `_grab_all_screens_composited` -- the same routine
    `QtNativeX11Backend` uses.

    Unlike Wayland, where a client cannot read the screen directly and
    `grabWindow` comes back black, Windows lets Qt read real pixels this
    way -- confirmed on an actual three-monitor Windows desktop (one
    screen to the right of the primary, one above-and-left of it, i.e. a
    virtual desktop with both a negative x and a negative y origin): every
    monitor came back with its own real, distinct content, not a black
    image and not three copies of the primary. Registered first, same
    reasoning as `QtNativeX11Backend`: free to check, nothing to spawn.
    """

    def name(self) -> str:
        return "qt-native"

    def is_available(self) -> bool:
        return platform.is_windows()

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "not running on Windows"

    def capture(self) -> Frame:
        if _screens_differ_in_scale():
            return self._capture_mixed_scale()
        ratio = QGuiApplication.primaryScreen().devicePixelRatio()
        return _grab_all_screens_composited(ratio)

    def _capture_mixed_scale(self) -> Frame:
        """Each screen's `grabWindow(0)` kept at its own native size, for
        `_frame_from_screen_images` -- compositing them at the primary's one
        ratio, as the uniform path does, resampled every other screen and
        put it at the wrong place in the image."""
        shots = []
        for screen in QGuiApplication.screens():
            pixmap = screen.grabWindow(0)
            if pixmap.isNull():
                raise RuntimeError("qt-native: grabWindow returned an empty image for a screen")
            shots.append((QRectF(screen.geometry()), pixmap.toImage()))
        return _frame_from_screen_images(shots)


class _BitmapInfoHeader(ctypes.Structure):
    """Win32 `BITMAPINFOHEADER`, just enough of it for `GetDIBits()` below
    -- ctypes has no symbolic version of this struct built in."""

    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


class Win32GdiBackend(CaptureBackend):
    """Fallback for Windows when Qt's own `grabWindow` doesn't cover the
    whole virtual desktop -- goes straight to the Win32 GDI API via
    `ctypes` instead. Stdlib, not a new dependency; see CLAUDE.md on why
    that distinction matters here.

    One `BitBlt` from the desktop DC, sized and positioned by
    `GetSystemMetrics(SM_*VIRTUALSCREEN)`, grabs every monitor's pixels in
    a single call -- the OS handing back the whole virtual desktop at
    once, rather than one grab per monitor composited afterwards
    client-side the way the qt-native backend does.

    The resulting image's *physical* pixel size can differ from Qt's own
    logical geometry under display scaling; `Frame.crop()` already
    tolerates exactly that mismatch (see its own docstring), so logical
    origin/size here are still taken from `_virtual_desktop_geometry()`,
    same as every shell-out backend in this file — not trusted from GDI's
    own physical-pixel numbers, which have no notion of Qt's logical space.
    """

    _SM_XVIRTUALSCREEN = 76
    _SM_YVIRTUALSCREEN = 77
    _SM_CXVIRTUALSCREEN = 78
    _SM_CYVIRTUALSCREEN = 79
    _SRCCOPY = 0x00CC0020

    def name(self) -> str:
        return "win32-gdi"

    def is_available(self) -> bool:
        return platform.is_windows()

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "not running on Windows"

    def capture(self) -> Frame:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32

        width = user32.GetSystemMetrics(self._SM_CXVIRTUALSCREEN)
        height = user32.GetSystemMetrics(self._SM_CYVIRTUALSCREEN)
        phys_x = user32.GetSystemMetrics(self._SM_XVIRTUALSCREEN)
        phys_y = user32.GetSystemMetrics(self._SM_YVIRTUALSCREEN)
        if width <= 0 or height <= 0:
            raise RuntimeError("win32-gdi: GetSystemMetrics reported an empty virtual screen")

        screen_dc = user32.GetDC(0)
        if not screen_dc:
            raise RuntimeError("win32-gdi: GetDC(0) failed")
        try:
            image = self._blit_to_image(gdi32, screen_dc, phys_x, phys_y, width, height)
        finally:
            # Ours to release: GetDC(0) hands back a shared DC to the whole
            # screen, not one this call owns, and leaking it degrades every
            # other app's drawing until the process exits.
            user32.ReleaseDC(0, screen_dc)

        if image.isNull():
            raise RuntimeError("win32-gdi: produced an unreadable image")

        if _screens_differ_in_scale():
            return self._split_by_monitor(image, QPointF(phys_x, phys_y))

        virtual_rect = _virtual_desktop_geometry()
        return Frame(
            image=image,
            logical_origin=virtual_rect.topLeft(),
            logical_size=virtual_rect.size(),
        )

    def _split_by_monitor(self, image: QImage, image_origin_physical: QPointF) -> Frame:
        """Cut the one physical-pixel blit into each monitor's native image
        and pair it with that screen's logical rect.

        Needed only when screens differ in scale: the blit is physical
        pixels throughout, and Qt's logical union is no uniform division of
        it then (screens keep their native top-left, sizes shrink by each
        one's own scale), so pairing the whole blit with that union -- as
        the uniform case does -- would put every crop in the wrong place.
        Raises when the monitors cannot be matched to Qt's screens with
        confidence, so the registry reports this backend as failed rather
        than handing back a frame that looks right and crops wrong.
        """
        mapping = WindowsWindowGeometryProvider().monitor_map()
        if not mapping:
            raise RuntimeError(
                "win32-gdi: screens differ in scale and the monitors could not be "
                "matched to Qt's screens"
            )
        shots = []
        for physical, logical, _scale in mapping:
            # Physical virtual-screen coords -> pixels of this blit.
            in_image = physical.translated(-image_origin_physical).toRect()
            shots.append((logical, image.copy(in_image)))
        return _frame_from_screen_images(shots)

    def _blit_to_image(self, gdi32, screen_dc, x, y, width, height) -> QImage:
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
        old_bitmap = gdi32.SelectObject(mem_dc, bitmap)
        try:
            if not gdi32.BitBlt(mem_dc, 0, 0, width, height, screen_dc, x, y, self._SRCCOPY):
                raise RuntimeError("win32-gdi: BitBlt failed")

            header = _BitmapInfoHeader()
            header.biSize = ctypes.sizeof(_BitmapInfoHeader)
            header.biWidth = width
            # Negative: a top-down DIB, matching QImage's own row order --
            # without this the image comes back upside down.
            header.biHeight = -height
            header.biPlanes = 1
            header.biBitCount = 32
            header.biCompression = 0  # BI_RGB

            buffer = ctypes.create_string_buffer(width * height * 4)
            if not gdi32.GetDIBits(mem_dc, bitmap, 0, height, buffer, ctypes.byref(header), 0):
                raise RuntimeError("win32-gdi: GetDIBits failed")

            # .copy(): QImage(buffer, ...) only aliases the buffer, which
            # goes out of scope (and can be freed) once this method
            # returns -- the Frame this builds must own its own pixels.
            return QImage(
                buffer, width, height, width * 4, QImage.Format.Format_RGB32
            ).copy()
        finally:
            gdi32.SelectObject(mem_dc, old_bitmap)
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(mem_dc)


def _gdi_grab_rect(x: int, y: int, width: int, height: int) -> bytes:
    """One `BitBlt` of a physical-pixel screen rect, as top-down BGRX bytes.

    Safe to call from several threads at once: every handle here is made
    and released inside the call, and ctypes drops the GIL for the blit.
    The prototypes are declared on private `WinDLL` instances because a
    handle is pointer-sized and ctypes' default `c_int` conversion truncates
    one on 64-bit Windows.
    """
    user32 = ctypes.WinDLL("user32")
    gdi32 = ctypes.WinDLL("gdi32")
    handle = ctypes.c_void_p
    user32.GetDC.restype, user32.GetDC.argtypes = handle, [handle]
    user32.ReleaseDC.argtypes = [handle, handle]
    gdi32.CreateCompatibleDC.restype, gdi32.CreateCompatibleDC.argtypes = handle, [handle]
    gdi32.CreateDIBSection.restype = handle
    gdi32.CreateDIBSection.argtypes = [
        handle, ctypes.c_void_p, ctypes.c_uint,
        ctypes.POINTER(ctypes.c_void_p), handle, ctypes.c_uint32,
    ]
    gdi32.SelectObject.restype, gdi32.SelectObject.argtypes = handle, [handle, handle]
    gdi32.BitBlt.argtypes = [
        handle, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        handle, ctypes.c_int, ctypes.c_int, ctypes.c_uint32,
    ]
    gdi32.DeleteObject.argtypes = [handle]
    gdi32.DeleteDC.argtypes = [handle]

    screen_dc = user32.GetDC(None)
    if not screen_dc:
        raise RuntimeError("win32-monitors: GetDC(0) failed")
    mem_dc = bitmap = None
    try:
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        header = _BitmapInfoHeader()
        header.biSize = ctypes.sizeof(_BitmapInfoHeader)
        header.biWidth = width
        # Negative: top-down rows, QImage's own order.
        header.biHeight = -height
        header.biPlanes = 1
        header.biBitCount = 32
        bits = ctypes.c_void_p()
        # A DIB section rather than CreateCompatibleBitmap + GetDIBits: the
        # blit lands straight in memory this process can read, which is one
        # full copy of the monitor fewer.
        bitmap = gdi32.CreateDIBSection(
            screen_dc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0
        )
        if not mem_dc or not bitmap or not bits:
            raise RuntimeError("win32-monitors: could not create a bitmap to grab into")
        old_bitmap = gdi32.SelectObject(mem_dc, bitmap)
        try:
            if not gdi32.BitBlt(
                mem_dc, 0, 0, width, height, screen_dc, x, y, _GDI_SRCCOPY_CAPTUREBLT
            ):
                raise RuntimeError("win32-monitors: BitBlt failed")
            return ctypes.string_at(bits, width * height * 4)
        finally:
            gdi32.SelectObject(mem_dc, old_bitmap)
    finally:
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if mem_dc:
            gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)


# SRCCOPY | CAPTUREBLT -- what Qt's own grabWindow passes, so layered
# windows are in the picture exactly as they are for qt-native.
_GDI_SRCCOPY_CAPTUREBLT = 0x40CC0020


class Win32MonitorsBackend(CaptureBackend):
    """Every monitor grabbed at the same time, one `BitBlt` per thread.

    Reading a monitor back from the compositor is the whole cost of a
    Windows capture, and it is paid per monitor. Measured on a desk of three
    2560x1440 monitors: qt-native's three `grabWindow` calls, one after the
    other, 75-87 ms; one `BitBlt` of the whole virtual screen, 68 ms; three
    blits on three threads, 34 ms. That is most of the wait between the
    shortcut and the overlay, so this is tried first.

    The grab is still one instant, before any selection -- the threads are
    how it is taken, not when.

    Needs each monitor's physical rect paired with its logical one, which
    `WindowsWindowGeometryProvider.monitor_map` builds and verifies. When
    that map is not available this raises, and the registry moves on to
    qt-native rather than guessing.
    """

    def name(self) -> str:
        return "win32-monitors"

    def is_available(self) -> bool:
        return platform.is_windows()

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "not running on Windows"

    def capture(self) -> Frame:
        mapping = WindowsWindowGeometryProvider().monitor_map()
        if not mapping:
            raise RuntimeError(
                "win32-monitors: the monitors could not be matched to Qt's screens"
            )
        physical_rects = [physical.toRect() for physical, _logical, _scale in mapping]
        # Held until the frame is built: each QImage below only aliases its
        # bytes, which saves copying every monitor a second time.
        grabbed = self._grab_all(physical_rects)
        shots = [
            (
                logical,
                QImage(
                    pixels, rect.width(), rect.height(), rect.width() * 4,
                    QImage.Format.Format_RGB32,
                ),
            )
            for (_physical, logical, _scale), rect, pixels in zip(
                mapping, physical_rects, grabbed
            )
        ]
        if _screens_differ_in_scale():
            # .copy(): these images outlive `grabbed` as the screen frames.
            return _frame_from_screen_images(
                [(logical, image.copy()) for logical, image in shots]
            )
        return self._composite(shots)

    def _grab_all(self, physical_rects: "list[QRect]") -> list[bytes]:
        def grab(rect: QRect) -> bytes:
            return _gdi_grab_rect(rect.x(), rect.y(), rect.width(), rect.height())

        if len(physical_rects) == 1:
            return [grab(physical_rects[0])]
        with ThreadPoolExecutor(max_workers=len(physical_rects)) as pool:
            return list(pool.map(grab, physical_rects))

    @staticmethod
    def _composite(shots: "list[tuple[QRectF, QImage]]") -> Frame:
        """One image of the whole virtual desktop, each monitor's physical
        pixels placed at its logical rect times the one scale they share."""
        virtual_rect = _virtual_desktop_geometry()
        origin = virtual_rect.topLeft()
        ratio = QGuiApplication.primaryScreen().devicePixelRatio()
        image = QImage(
            round(virtual_rect.width() * ratio),
            round(virtual_rect.height() * ratio),
            QImage.Format.Format_RGB32,
        )
        # Monitors need not tile the union; what none covers stays black.
        image.fill(0)
        painter = QPainter(image)
        for logical, shot in shots:
            painter.drawImage(
                QPointF(
                    (logical.x() - origin.x()) * ratio,
                    (logical.y() - origin.y()) * ratio,
                ),
                shot,
            )
        # Closed before the Frame is built, per CLAUDE.md.
        painter.end()
        return Frame(image=image, logical_origin=origin, logical_size=virtual_rect.size())


def build_windows_registry() -> BackendRegistry:
    """The real Windows `BackendRegistry`: the parallel per-monitor grab
    first because it is the fastest, then qt-native, then the single-blit
    GDI fallback for whenever neither covers the whole virtual desktop.
    """
    registry = BackendRegistry()
    registry.add(Win32MonitorsBackend())
    registry.add(QtNativeWindowsBackend())
    registry.add(Win32GdiBackend())
    return registry


class _RECT(ctypes.Structure):
    """Win32 `RECT`, shared by `GetWindowRect` and
    `DwmGetWindowAttribute(..., DWMWA_EXTENDED_FRAME_BOUNDS, ...)` below --
    ctypes has no symbolic version of this struct built in either, same as
    `_BitmapInfoHeader` above.
    """

    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _MonitorInfoExW(ctypes.Structure):
    """Win32 `MONITORINFOEXW` -- `GetMonitorInfoW`'s output, for
    `Win32GeometryProvider.monitor_map`.

    `szDevice` is the trailing `WCHAR[32]` that makes this the EX variant;
    it is not read, but the struct must carry it or `cbSize` describes a
    shorter struct than the name promises and the call fails.
    """

    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", ctypes.c_uint32),
        ("szDevice", ctypes.c_wchar * 32),
    ]


class _MonitorInfo(ctypes.Structure):
    """Win32 `MONITORINFO`, just enough of it for `GetMonitorInfoW()` below
    -- ctypes has no symbolic version of this struct either, same as
    `_RECT` above. `cbSize` must be set to `sizeof(_MonitorInfo)` before
    the call, per the Win32 convention every size-prefixed struct here
    follows.
    """

    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", ctypes.c_uint32),
    ]


def _pair_monitors_with_screens(
    monitors: "list[tuple[QRectF, float]]", screens: "list[QRectF]"
) -> "list[tuple[QRectF, QRectF, float]]":
    """Pair each Win32 monitor `(physical rect, scale)` with the logical
    rect of the Qt screen showing it, or `[]` when a pair fails to verify.

    Paired by **top-left corner** where every screen has a monitor at its
    own: Qt scales a screen's size but leaves its origin where Windows put
    it. That matters for two monitors of the same size, which pass the size
    check either way round -- and Qt lists the primary first while
    `EnumDisplayMonitors` uses the system's order, so paired by index their
    pixels could land on each other's screens. Where the corners do not
    line up for every screen, the lists are paired by index as before.

    Either way each pair is then verified by size, rounded: a 150% scale
    on an odd pixel count does not divide evenly and Qt rounds too, so a
    pixel of disagreement is arithmetic, not a mismatched monitor.
    """
    if not monitors or len(monitors) != len(screens):
        return []
    by_corner = {
        (round(physical.x()), round(physical.y())): (physical, scale)
        for physical, scale in monitors
    }
    corners = [(round(screen.x()), round(screen.y())) for screen in screens]
    if len(by_corner) == len(monitors) and all(c in by_corner for c in corners):
        ordered = [by_corner[corner] for corner in corners]
    else:
        ordered = monitors
    mapping: list[tuple[QRectF, QRectF, float]] = []
    for (physical, scale), logical in zip(ordered, screens):
        if (
            round(physical.width() / scale) != round(logical.width())
            or round(physical.height() / scale) != round(logical.height())
        ):
            return []
        mapping.append((physical, logical, scale))
    return mapping


class WindowsWindowGeometryProvider:
    """Real per-window geometry source for Windows' window-selection mode
    (SNX-90).

    Duck-types `overlay.GeometryProvider`'s shape (`is_available()`,
    `window_at()`) without importing it, same reasoning as
    `X11WindowGeometryProvider` above: `overlay.py` already imports `Frame`
    from this module, so importing back would create a cycle.

    Unlike X11 -- where a client cannot enumerate other windows itself on
    Wayland, so `wmctrl`/`xwininfo` have to ask a window manager instead --
    Windows has no such restriction: `EnumWindows` answers directly, via
    `ctypes`, no new dependency (per CLAUDE.md).

    Several Windows-specific wrinkles decide whether the result actually
    looks right:

    * `GetWindowRect` includes the invisible resize border DWM draws
      around a modern window (a few pixels of dead space for resize
      grabbing that is not part of what the user sees) -- padding the
      snapped selection out unless the *extended frame bounds* DWM tracks
      separately (`DwmGetWindowAttribute` with
      `DWMWA_EXTENDED_FRAME_BOUNDS`) are used instead. `GetWindowRect` is
      only a fallback, for the rare case `DwmGetWindowAttribute` itself
      fails.
    * A window can be enumerated by `EnumWindows` while hidden, minimised,
      or cloaked (DWM hides a window this way during a virtual-desktop
      switch or a suspended UWP app, without closing it) -- all three are
      dropped here, or the picker would snap to something the user cannot
      see.
    * The shell's own desktop and workspace windows (Progman/WorkerW,
      hosting the desktop icons/wallpaper) and the taskbar
      (Shell_TrayWnd/Shell_SecondaryTrayWnd) are real, visible,
      non-minimised top-level windows -- they pass every check above and
      would otherwise be offered as pickable "windows" (SNX-94: probing an
      empty area of the desktop returned the entire virtual desktop, as
      wide as every monitor combined, as though it were one). Excluded by
      class name (`_is_shell_window`), since that is what actually
      identifies them -- there is no visibility flag or attribute that
      says "this is shell chrome, not an application".
    * As a second, independent line of defense, a window whose rect is
      larger than the monitor it sits on is never offered either
      (`_is_larger_than_its_monitor`) -- Progman/WorkerW would already
      fail this (they span the whole virtual desktop, wider than any one
      monitor), but this also catches anything else sized past its own
      monitor without happening to be one of the four named shell
      classes. A window exactly the size of the monitor it's on -- a
      genuine full-screen window, e.g. a borderless game -- is not
      "larger than" it and passes this check.
    """

    # Mirrors X11WindowGeometryProvider._CACHE_SECONDS: overlay.py's window
    # mode calls window_at() from mouseMoveEvent, at mouse-move frequency,
    # so re-enumerating every window on every hover would make the
    # highlight stutter behind the cursor.
    _CACHE_SECONDS = 0.2
    _DWMWA_CLOAKED = 14
    _DWMWA_EXTENDED_FRAME_BOUNDS = 9
    _MONITOR_DEFAULTTONEAREST = 2

    # Win32 class names of the shell's own chrome -- Progman and WorkerW
    # host the desktop wallpaper/icons (WorkerW is created alongside
    # Progman on modern Windows and can also span the whole virtual
    # desktop), Shell_TrayWnd is the primary taskbar and
    # Shell_SecondaryTrayWnd is a taskbar on a secondary monitor. None of
    # these is something a user ever means by "window".
    _SHELL_CLASS_NAMES = frozenset(
        {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
    )

    def __init__(self):
        self._cache: list[tuple[str, QRectF]] | None = None
        self._cache_time: float | None = None

    def is_available(self) -> bool:
        return platform.is_windows()

    # Chromium-family executables. Firefox is deliberately absent: it has
    # no `Chrome_RenderWidgetHostHWND` equivalent, so there is nothing to
    # find and `browser_viewport()` correctly answers None for it. Matched
    # case-insensitively -- Windows filenames are.
    _BROWSER_PROCESSES = frozenset(
        {"chrome.exe", "msedge.exe", "brave.exe", "vivaldi.exe", "opera.exe"}
    )

    # The child window Chromium puts the page itself in. Its rect is the
    # viewport: everything below the tab strip, the address bar and the
    # bookmarks bar, and nothing of them.
    _RENDER_WIDGET_CLASS = "Chrome_RenderWidgetHostHWND"

    def _process_name(self, hwnd) -> str:
        """The executable name owning `hwnd` ("brave.exe"), or "".

        `QueryFullProcessImageNameW` rather than `GetModuleFileNameExW`:
        it needs only PROCESS_QUERY_LIMITED_INFORMATION (0x1000), which a
        normal-integrity process is granted for other normal-integrity
        processes. The fuller right `GetModuleFileNameEx` wants is refused
        for anything elevated, which would make this answer "" for a
        browser started as administrator.
        """
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
        except (AttributeError, OSError):
            return ""
        pid = ctypes.c_uint32(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        handle = kernel32.OpenProcess(0x1000, False, pid.value)
        if not handle:
            return ""
        try:
            buffer = ctypes.create_unicode_buffer(260)
            size = ctypes.c_uint32(len(buffer))
            if not kernel32.QueryFullProcessImageNameW(
                handle, 0, buffer, ctypes.byref(size)
            ):
                return ""
            return buffer.value.rsplit("\\", 1)[-1]
        finally:
            kernel32.CloseHandle(handle)

    def _viewport_of(self, user32, hwnd) -> "QRectF | None":
        """The page rect of Chromium window `hwnd`, in physical pixels.

        A Chromium window carries **more than one**
        `Chrome_RenderWidgetHostHWND`, and only one of them is the page.
        Measured on a real browser window:

            render widget  visible=False  rect=(2560,0)   8px below the frame
            render widget  visible=True   rect=(2560,81)  89px below it

        The hidden one starts level with the top of the window -- it would
        take the tab strip and the address bar with it. `IsWindowVisible`
        separates them cleanly, and is the whole of the rule.

        None when the window has no visible one, which is what a
        non-Chromium window and a Chromium window that has not finished
        painting both look like.
        """
        found: list[QRectF] = []

        def _visit(child, _lparam) -> bool:
            buffer = ctypes.create_unicode_buffer(256)
            if not user32.GetClassNameW(child, buffer, len(buffer)):
                return True
            if buffer.value != self._RENDER_WIDGET_CLASS:
                return True
            if not user32.IsWindowVisible(child):
                return True
            rect = _RECT()
            if not user32.GetWindowRect(child, ctypes.byref(rect)):
                return True
            width = rect.right - rect.left
            height = rect.bottom - rect.top
            if width > 0 and height > 0:
                found.append(QRectF(rect.left, rect.top, width, height))
            return True

        child_proc = ctypes.WINFUNCTYPE(
            ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p
        )(_visit)
        user32.EnumChildWindows(hwnd, child_proc, 0)
        if not found:
            return None
        # Largest, on the vanishingly rare chance a window carries two
        # visible ones: the page is the biggest thing in a browser window.
        return max(found, key=lambda r: r.width() * r.height())

    def browser_viewport(self) -> "tuple[str, QRectF] | None":
        """`(tab title, absolute logical viewport rect)` for the frontmost
        browser window, or None when there is not one.

        The frontmost *browser* rather than the foreground window, because
        by the time the user is choosing a capture mode the foreground
        window is snipux's own overlay. `EnumWindows` visits in Z-order, so
        the first Chromium window it reaches is the one the user was
        looking at.

        Windows belonging to this process are skipped by PID. The overlay
        would usually be dropped anyway -- it spans the whole virtual
        desktop, which `_is_larger_than_its_monitor` already rejects -- but
        "usually" is not a thing to rely on for correctness.

        The title is the window's, and on every Chromium browser that *is*
        the focused tab's title. It is returned unparsed: stripping the
        trailing " - Brave" would be a per-browser guess, and the caller
        wants it to label a capture, not to identify a page.
        """
        if not self.is_available():
            return None
        try:
            user32 = ctypes.windll.user32
            dwmapi = ctypes.windll.dwmapi
            kernel32 = ctypes.windll.kernel32
        except (AttributeError, OSError):
            return None

        own_pid = kernel32.GetCurrentProcessId()
        mapping = self.monitor_map()
        found: list[tuple[str, QRectF]] = []

        def _visit(hwnd, _lparam) -> bool:
            if found:
                return False  # Z-order: the first match is the frontmost
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            if self._is_cloaked(dwmapi, hwnd):
                return True
            pid = ctypes.c_uint32(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == own_pid:
                return True
            if self._process_name(hwnd).lower() not in self._BROWSER_PROCESSES:
                return True
            viewport = self._viewport_of(user32, hwnd)
            if viewport is None:
                return True
            found.append(
                (self._window_title(user32, hwnd), self._to_logical(viewport, mapping))
            )
            return False

        enum_proc = ctypes.WINFUNCTYPE(
            ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p
        )(_visit)
        user32.EnumWindows(enum_proc, 0)
        return found[0] if found else None

    def active_window(self) -> "tuple[str, QRectF] | None":
        """`(title, absolute logical frame rect)` of the foreground window,
        or None when it is not one to take.

        `GetForegroundWindow`, asked while the overlay is still hidden (see
        `GeometryProvider.active_window`), so it is still the user's window.
        The rect is `_frame_bounds`, the same extended frame bounds a
        Window-mode pick of that window gives: the frame DWM draws, without
        the invisible resize border `GetWindowRect` adds around it.

        None when the foreground window belongs to this process -- Settings,
        say -- or is the shell's desktop or taskbar. Neither is walked past
        to the window behind it. That would be a guess at what the user
        meant, where a greyed row with its reason is not. Hidden, minimised
        and cloaked windows are refused for `list_windows`' reasons.

        `_is_larger_than_its_monitor` is deliberately not applied. In the
        hover list it guards against shell windows spanning the desktop,
        which are refused by class here anyway, so all it could add is
        refusing a window the user has sized past their monitor -- and the
        overlay clips to the frame for that.
        """
        if not self.is_available():
            return None
        try:
            user32 = ctypes.windll.user32
            dwmapi = ctypes.windll.dwmapi
            kernel32 = ctypes.windll.kernel32
        except (AttributeError, OSError):
            return None

        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = ctypes.c_uint32(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == kernel32.GetCurrentProcessId():
            return None
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return None
        if self._is_cloaked(dwmapi, hwnd) or self._is_shell_window(user32, hwnd):
            return None
        rect = self._frame_bounds(dwmapi, user32, hwnd)
        if rect is None:
            return None
        # Physical pixels until this line, like every Win32 rect here (see
        # `monitor_map`), and converted at the one place it leaves the class.
        return self._window_title(user32, hwnd), self._to_logical(rect)

    def monitor_map(self) -> "list[tuple[QRectF, QRectF, float]]":
        """`[(physical monitor rect, logical screen rect, scale)]`, or `[]`
        when the two cannot be matched up with confidence.

        Everything Win32 reports here -- `GetWindowRect`,
        `DwmGetWindowAttribute`, `GetMonitorInfoW` -- is in **physical**
        pixels, because Qt6 makes this process per-monitor DPI aware
        (measured: `GetProcessDpiAwareness` answers
        `PER_MONITOR_DPI_AWARE`). `GeometryProvider` promises **logical**
        rects. At 100% scaling the two are numerically identical, which is
        why this went unnoticed -- the development desk is three monitors
        at 96 DPI, so every rect was right by coincidence.

        The map is built rather than computed from a formula, and then
        checked. Qt's logical layout is not a simple global divide once
        monitors differ in scale, so each Win32 monitor is paired with a
        `QScreen` and the pair is *verified*: the monitor's physical size
        divided by its own DPI scale must equal that screen's logical size
        (`_pair_monitors_with_screens`, which also says how they are
        paired).

        `[]` when any pair fails to verify, when the DPI cannot be read, or
        when the counts differ. `_to_logical` then returns rects unchanged,
        which is exactly today's behaviour: a guess would be worse than the
        identity, and the identity is already correct everywhere the scales
        are 1.0.
        """
        if not self.is_available():
            return []
        try:
            user32 = ctypes.windll.user32
            shcore = ctypes.windll.shcore
        except (AttributeError, OSError):
            return []

        handles: list = []

        def _visit(handle, _hdc, _rect, _lparam) -> bool:
            handles.append(handle)
            return True

        monitor_proc = ctypes.WINFUNCTYPE(
            ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_void_p, ctypes.c_void_p,
        )(_visit)
        user32.EnumDisplayMonitors(None, None, monitor_proc, 0)

        screens = QGuiApplication.screens()
        if not handles or len(handles) != len(screens):
            return []

        monitors: list[tuple[QRectF, float]] = []
        for handle in handles:
            info = _MonitorInfoExW()
            info.cbSize = ctypes.sizeof(_MonitorInfoExW)
            if not user32.GetMonitorInfoW(handle, ctypes.byref(info)):
                return []
            dpi_x, dpi_y = ctypes.c_uint(), ctypes.c_uint()
            # MDT_EFFECTIVE_DPI (0): the scale the user actually set, which
            # is what Qt divides by -- not the panel's raw DPI.
            if shcore.GetDpiForMonitor(handle, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) != 0:
                return []
            if dpi_x.value <= 0:
                return []
            rect = info.rcMonitor
            monitors.append((
                QRectF(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top),
                dpi_x.value / 96.0,
            ))
        return _pair_monitors_with_screens(
            monitors, [QRectF(screen.geometry()) for screen in screens]
        )

    def _to_logical(self, physical: QRectF, mapping=None) -> QRectF:
        """A physical-pixel rect -> the absolute logical rect this class
        promises. Unchanged when there is no verified map to use.

        Mapped against the monitor the rect's **centre** falls on, so a
        window straddling a bezel resolves to one monitor rather than being
        stretched between two scales. Straddling monitors at different
        scales has no single correct answer; the one the window is mostly
        on is the useful one.

        `mapping` is injectable so the conversion can be tested at scales
        this machine does not have -- the whole bug is that it is invisible
        at 1.0, so a test that could only run at 1.0 would prove nothing.
        """
        mapping = self.monitor_map() if mapping is None else mapping
        if not mapping:
            return physical
        centre = physical.center()
        for monitor, logical, scale in mapping:
            if monitor.contains(centre):
                return QRectF(
                    logical.x() + (physical.x() - monitor.x()) / scale,
                    logical.y() + (physical.y() - monitor.y()) / scale,
                    physical.width() / scale,
                    physical.height() / scale,
                )
        return physical

    def list_windows(self) -> list[tuple[str, QRectF]]:
        """(title, absolute logical rect) for every visible, non-minimised,
        non-cloaked top-level window, topmost first.

        `EnumWindows` already visits windows in top-to-bottom Z-order, so
        -- unlike `XwininfoWindowGeometryProvider`, which has to reverse
        `xwininfo`'s bottom-first order -- no re-sorting is needed to make
        "the topmost window wins" (window_at()'s first match) true.
        """
        now = time.monotonic()
        if (
            self._cache is not None
            and self._cache_time is not None
            and now - self._cache_time < self._CACHE_SECONDS
        ):
            return self._cache
        windows = self._list_windows_uncached()
        self._cache = windows
        self._cache_time = now
        return windows

    def _list_windows_uncached(self) -> list[tuple[str, QRectF]]:
        if not self.is_available():
            return []
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi

        windows: list[tuple[str, QRectF]] = []
        # Built once per enumeration, not per window: it walks every
        # monitor and this runs for every window on screen.
        mapping = self.monitor_map()

        def _visit(hwnd, _lparam) -> bool:
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True  # keep enumerating
            if self._is_cloaked(dwmapi, hwnd):
                return True
            if self._is_shell_window(user32, hwnd):
                return True
            rect = self._frame_bounds(dwmapi, user32, hwnd)
            if rect is None:
                return True
            if self._is_larger_than_its_monitor(user32, hwnd, rect):
                return True
            # Converted here, at the one place a rect leaves this class,
            # and deliberately *after* `_is_larger_than_its_monitor`: that
            # comparison is physical-against-physical and stays correct
            # only while both sides are untouched.
            windows.append(
                (self._window_title(user32, hwnd), self._to_logical(rect, mapping))
            )
            return True

        # ctypes.WINFUNCTYPE is only constructed here, guarded by
        # is_available() above -- it doesn't exist off Windows at all, so
        # referencing it at module/class-body scope would break importing
        # this module on Linux, where the rest of this file's tests run.
        enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(_visit)
        user32.EnumWindows(enum_proc, 0)
        return windows

    def _is_cloaked(self, dwmapi, hwnd) -> bool:
        cloaked = ctypes.c_int(0)
        ok = dwmapi.DwmGetWindowAttribute(
            hwnd, self._DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
        )
        return ok == 0 and cloaked.value != 0

    def _is_shell_window(self, user32, hwnd) -> bool:
        """True for the shell's own desktop/workspace/taskbar chrome (see
        `_SHELL_CLASS_NAMES`) -- these are real, visible, non-minimised,
        non-cloaked top-level windows, so class name is the only thing
        that actually distinguishes them from an application window.
        """
        buffer = ctypes.create_unicode_buffer(256)
        if not user32.GetClassNameW(hwnd, buffer, len(buffer)):
            return False
        return buffer.value in self._SHELL_CLASS_NAMES

    def _monitor_rect(self, user32, hwnd) -> QRectF | None:
        """The rect (absolute logical coordinates, same space as
        `_frame_bounds`) of the monitor `hwnd` sits on -- `MONITOR_
        DEFAULTTONEAREST` so a window straddling two monitors, or one
        whose reported position is briefly off every monitor mid-move,
        still gets an answer instead of none at all. `None` only when
        Windows itself can't answer (no monitors, or a stale handle),
        which `_is_larger_than_its_monitor` treats as "can't tell, so
        don't drop the window for it".
        """
        hmonitor = user32.MonitorFromWindow(hwnd, self._MONITOR_DEFAULTTONEAREST)
        if not hmonitor:
            return None
        info = _MonitorInfo()
        info.cbSize = ctypes.sizeof(_MonitorInfo)
        if not user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
            return None
        monitor = info.rcMonitor
        width = monitor.right - monitor.left
        height = monitor.bottom - monitor.top
        if width <= 0 or height <= 0:
            return None
        return QRectF(monitor.left, monitor.top, width, height)

    def _is_larger_than_its_monitor(self, user32, hwnd, rect: QRectF) -> bool:
        """True when `rect` doesn't fit within the monitor `hwnd` sits on.

        A defense in depth alongside `_is_shell_window`, not a duplicate
        of it: Progman/WorkerW would already fail this (they span the
        whole virtual desktop), but this also catches anything else
        sized past its own monitor without being one of the four named
        shell classes. Strictly greater-than, so a window exactly the
        size of the monitor it's on -- a genuine full-screen window -- is
        never dropped by this check.
        """
        monitor_rect = self._monitor_rect(user32, hwnd)
        if monitor_rect is None:
            return False
        return rect.width() > monitor_rect.width() or rect.height() > monitor_rect.height()

    def _frame_bounds(self, dwmapi, user32, hwnd) -> QRectF | None:
        rect = _RECT()
        ok = dwmapi.DwmGetWindowAttribute(
            hwnd,
            self._DWMWA_EXTENDED_FRAME_BOUNDS,
            ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        if ok != 0 and not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        if width <= 0 or height <= 0:
            return None
        return QRectF(rect.left, rect.top, width, height)

    def _window_title(self, user32, hwnd) -> str:
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        return buffer.value

    def window_at(self, point: QPointF) -> QRectF | None:
        for _title, rect in self.list_windows():
            if rect.contains(point):
                return rect
        return None

    def window_named_at(self, point: QPointF):
        """`(title, rect)` for the window under `point` -- the hover
        preview names what it is about to take.

        The same body as the two X11 providers', needed here for the same
        reason: overlay.py's `mouseMoveEvent` calls this on every move
        while Window mode is armed, and duck-typing the ABC means its
        default never arrives.
        """
        for title, rect in self.list_windows():
            if rect.contains(point):
                return title, rect
        return None


class UnsupportedPlatformBackend(CaptureBackend):
    """Placeholder registered by a platform whose `Platform.build_capture_registry()`
    (see `snipux/platform/__init__.py`) has no real backend implemented yet
    -- macOS today (SNX-88 gave Windows a real one).

    Always unavailable, so `BackendRegistry.capture()` never reaches
    `capture()` below -- CLAUDE.md's "no backend constructed on a platform
    it cannot run on" is about running one, and this is only ever named,
    never run. What it buys over the registry staying empty is that
    `unavailable_reason()` names the platform: `--list-backends` on Windows
    would otherwise print "no backends registered", which reads exactly
    like a bug rather than the honest, still-unimplemented state it is.
    """

    def __init__(self, platform_name: str):
        self._platform_name = platform_name

    def name(self) -> str:
        return f"{self._platform_name.lower()}-native"

    def is_available(self) -> bool:
        return False

    def unavailable_reason(self) -> str | None:
        return f"{self._platform_name} capture is not implemented yet"

    def capture(self) -> Frame:
        # Never reached in practice: is_available() is always False, so
        # BackendRegistry.capture() skips straight past this backend.
        # Raising plainly here (rather than pretending to succeed) is what
        # keeps that true if something ever calls capture() directly.
        raise NotImplementedError(self.unavailable_reason())
