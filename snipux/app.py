"""Controller, tray, and CLI entry point.

`build_default_registry()` wires the real capture backends in by asking
`platform.current.build_capture_registry()` (SNX-86) -- it used to pick
`capture.py`'s X11 or Wayland registry (or both, on an unrecognised session
type) itself, by branching on `detect_session_type()` directly, but that has
no answer at all on a platform with no notion of an X11/Wayland session
type. See `snipux/platform/__init__.py` for why that choice now lives
behind the platform seam instead.

`copy_image_to_clipboard`/`copy_text_to_clipboard`/`save_image` also live
here rather than in `overlay.py`: this is the module with no existing reason
to avoid `subprocess`/`shutil`/filesystem code (`capture.py` already owns
that pattern for backends; `overlay.py` is scoped to widget/painting code).
`app.py` has no reason to import `overlay.py`'s
`OverlayWindow.copy`/`copy_text`/`save`, so `overlay.py` importing these
functions from here (deferred, to avoid a circular import) stays
one-directional.

`copy_file_to_clipboard`/`finish_recording` sit next to them for the same
reason: recording has no bitmap to put on the clipboard, only a file, so
copying it is a sibling function rather than a branch inside
`copy_image_to_clipboard`.
"""

from __future__ import annotations

import argparse
import datetime
import errno
import gc
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from functools import partial
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import (
    QElapsedTimer,
    QEventLoop,
    QMarginsF,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QSizeF,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QImageReader,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (
    QApplication,
    QLabel,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
    QWidget,
)

from snipux.flowbars import (
    CountdownNumeral,
    FlowMenu,
    MenuReopenGuard,
    RecordingBar,
    RegionFrame,
)
from snipux.capture import (
    HyprlandWindowGeometryProvider,
    XwininfoWindowGeometryProvider,
    BackendRegistry,
    CaptureError,
    Frame,
    WindowsWindowGeometryProvider,
    X11WindowGeometryProvider,
    detect_session_type,
)
from snipux.overlay import (
    GeometryProvider,
    OverlayWindow,
    UnsupportedGeometryProvider,
    open_overlay,
    other_screens_nearest_first,
)
from snipux import (
    __version__,
    design,
    handoff,
    history,
    hostenv,
    log,
    output,
    platform,
    report,
    setup_desktop,
    updates,
)
# Re-exported: the controller calls these by bare name, and tests patch them
# here to intercept the controller's own calls.
from snipux.output import (
    copy_file_to_clipboard,
    copy_image_to_clipboard,
    copy_text_to_clipboard,
    save_image,
)
from snipux.platform.windows import HotkeyEventFilter, reattach_console
from snipux.recording import (
    RecorderRegistry,
    RecordingError,
    RecordingOptions,
    RecordingPartsError,
)
from snipux.pin import PinWindow
from snipux.editor import EditorWindow
from snipux.player import (
    FfmpegExporter,
    GifExporter,
    PlayerWindow,
    TrimState,
    system_ffmpeg,
)
from snipux.review import ReviewWindow
from snipux.settings import SettingsDialog


def finish_recording(path: Path, after: str) -> None:
    """Carry out whichever of recording's two destinations `after` names.

    The backends behind `platform.current.build_recording_registry()`
    already write straight to `path` while recording runs, so by the time
    this is called the file exists on disk either way -- there is no
    flatten-then-write step here the way stills has. "Instant" copies the
    finished file; "Save" is a no-op, because the file is already where it
    needs to be.

    Written as "only 'instant' acts" rather than "only 'save' is inert" so
    that a third destination added later stays inert here by default
    instead of silently being treated as a copy. "open" is inert for
    exactly that reason: it lands the file the way "save" does and the
    window is opened by the controller, which is the only thing that can
    own a window.
    """
    if after == "instant":
        copy_file_to_clipboard(path)


# What the pill reads between the Start press and the recorder actually
# running. Not a clock: see `_show_recording_chrome`.
_STARTING_LABEL = "Starting"

# How long to let the recording outline reach the screen before starting
# the backend anyway. It normally needs a frame or two; this only has to
# be long enough that a slow compositor is not mistaken for a stuck one.
_CHROME_PAINT_BUDGET_MS = 150

# `_land_recording_as_gif` has no ground-truth duration for the file it is
# converting -- getting one would mean decoding the recording first, the
# way the player does with a live `QMediaPlayer`, just to throw the number
# away a moment later. `FfmpegExporter`'s `-t` only ever caps the output;
# ffmpeg stops at end of input regardless, so a cap well past any plausible
# recording is exactly as correct as the real duration would have been.
_GIF_LAND_DURATION_CAP_S = 6 * 60 * 60.0


class _RecorderStarter(QObject):
    """Runs a recorder's blocking `start()` off the UI thread.

    `org.gnome.Shell.Screencast.ScreencastArea` takes ~500ms to answer --
    measured, and reproduced with `gdbus`, so it is Shell building its
    capture pipeline rather than anything snipux does. Called from the UI
    thread that whole time, the window stops painting and every control
    stops responding: reported as the app feeling stuck between pressing
    Record and recording.

    This does not make the recording start any sooner. Nothing can: the
    first frame lands when Shell says it does. It only stops the interface
    dying while that happens.

    The connection the backend opens therefore belongs to the worker thread
    and is used from the UI thread afterwards, by `stop()`. That is safe
    because it is a plain socket used strictly one thread at a time -- the
    signal below is what orders the two -- and not because jeepney promises
    anything about concurrent use, which it does not.
    """

    done = pyqtSignal()

    def __init__(self, registry, rect, path, audio_source="off", options=None):
        super().__init__()
        self._registry = registry
        self._rect = rect
        self._path = path
        self._audio_source = audio_source
        self._options = options
        self.result: tuple | None = None
        self.error: Exception | None = None
        self._finished = threading.Event()

    def run(self) -> None:
        """Worker thread. Never touches a widget."""
        try:
            self.result = self._registry.start(
                self._rect, self._path, self._audio_source, self._options
            )
        except Exception as exc:  # noqa: BLE001 - handed back, not swallowed
            self.error = exc
        finally:
            self._finished.set()
        # Queued, because this object lives on the UI thread: the receiver
        # runs there, which is what makes the result safe to read.
        self.done.emit()


    def wait_until_finished(self) -> None:
        """Block until `start()` has returned, for the reason
        `_RecorderStopper` gives. A recorder still starting when the app
        leaves would otherwise be a child process nobody ever stops."""
        self._finished.wait()


class _RecorderStopper(QObject):
    """Runs a recorder's blocking `stop()` off the UI thread -- the twin of
    `_RecorderStarter`, for a backend that says `stops_off_thread`.

    GNOME's stop joins a paused recording's pieces and muxes its sound with
    ffmpeg, synchronously, and gpu-screen-recorder's waits for the recorder
    to close its file. On the UI thread the bar sat on "Saving…" with the
    whole app unresponsive for as long as that took.

    Only the backend's `stop()` runs here. Landing the file -- the move,
    the player, every message -- stays on the UI thread, after this
    reports back.
    """

    done = pyqtSignal()

    def __init__(self, backend):
        super().__init__()
        self._backend = backend
        self.error: Exception | None = None
        self._finished = threading.Event()

    def run(self) -> None:
        """Worker thread. Never touches a widget."""
        try:
            self._backend.stop()
        except Exception as exc:  # noqa: BLE001 - handed back, not swallowed
            self.error = exc
        finally:
            self._finished.set()
        self.done.emit()

    def wait_until_finished(self) -> None:
        """Block until `stop()` has returned, however the wait for it ended.

        `QApplication.quit()` ends every running event loop, the nested one
        waiting on `done` included, so that loop returning does not mean
        the file is finished. Nothing may move or report on it until this
        says so.
        """
        self._finished.wait()


def _private_folder(folder: Path) -> bool:
    """Make `folder` if need be, and say whether it is this user's alone.

    The shared temp folder is anyone's to write in, so a name in it that is
    already there may be somebody else's: a symlink, or a folder they own
    and can look into while a recording is being written.
    """
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not hasattr(os, "getuid"):
        # Windows' temp folder is inside the user's own profile already.
        return True
    found = folder.lstat()
    if not stat.S_ISDIR(found.st_mode) or found.st_uid != os.getuid():
        return False
    folder.chmod(0o700)
    return True


def _recording_temp_dir() -> Path:
    """The one dedicated subdirectory a recording's working file lives
    under while it is in progress (recording.md ticket 9) -- created on
    demand, not assumed to exist.

    Not the bare system temp dir a placeholder `NamedTemporaryFile` used to
    land in directly: a dedicated subdirectory is what makes "everything
    already here at startup" (see `_sweep_recording_temp_dir`) mean
    "recordings this app itself left behind", rather than every other
    application's litter in `/tmp`.

    One per user, and readable by nobody else: a second person's snipux on
    the same machine could neither write in nor tidy a folder the first
    one's made. Raises `OSError` where none can be had.
    """
    owner = f"-{os.getuid()}" if hasattr(os, "getuid") else ""
    candidates = (
        Path(tempfile.gettempdir()) / f"snipux-recording{owner}",
        Path.home() / ".cache" / "snipux" / "recording",
    )
    refused: OSError | None = None
    for directory in candidates:
        try:
            if _private_folder(directory):
                return directory
        except OSError as exc:
            refused = exc
    raise refused or OSError(f"no folder of its own to record into: {candidates[0]}")


# Inside the folder above: what Copy put on the clipboard, which is a
# reference to the file and so needs it kept until the next launch.
_COPIED_FOLDER = "copied"
# Beside a thrown-away take Windows would not delete while its recorder had
# it open, so the next launch can tell it from one worth recovering.
_DISCARDED_SUFFIX = ".discarded"
# What joining a paused recording makes on the way. The pieces are still
# there for as long as these are, so they are never worth recovering.
_JOIN_LEFTOVERS = (".pieces.txt", ".av.webm", ".joined.webm")


def _recovered_folder() -> Path:
    """Where a recording that could not go where it was meant to is kept.

    Beside the default recordings and not in the folder Settings names:
    that folder is most often the one that just refused it.
    """
    return setup_desktop.default_recording_folder() / "Recovered"


def _move_whole(source: Path, destination: Path) -> None:
    """Move a finished recording, so that `destination` is all of it or
    absent.

    The folder recorded into and the one kept in are routinely on different
    disks, and `shutil.move` copies straight to the real name -- so a full
    disk left a stub there that looked like the recording. Copied under a
    `.part` name and renamed instead, the same as a picture is written.
    """
    try:
        os.rename(source, destination)
        return
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
    part = destination.with_name(f"{destination.name}.part")
    try:
        shutil.copy2(source, part)
        os.replace(part, destination)
    except OSError:
        part.unlink(missing_ok=True)
        raise
    _remove_take(source)


def _remove_take(path: Path) -> None:
    """Delete a recording nobody wants any more, or mark it for the next
    launch to delete where it cannot be deleted yet."""
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        log.note(f"Note: {path} could not be deleted yet: {exc}")
        try:
            path.with_name(path.name + _DISCARDED_SUFFIX).touch()
        except OSError:
            # The next launch will keep it, which is the safe way round.
            pass


def _unused_recording_path(folder: Path, extension: str) -> Path:
    """A name in `folder` no recording has yet, from the Settings pattern."""
    return output._unused_path(
        folder,
        setup_desktop.load_recording_filename_pattern(),
        extension,
        design.tokens.RECORDING_FILENAME_DEFAULT,
    )


def _keep_take(path: Path) -> Path | None:
    """Put a recording that could not be finished or saved somewhere it will
    be found, and return where it is -- or None when there is nothing to
    keep. Never raises: this is what runs when everything else has failed.

    The recordings folder, then the recovered one, then where it already
    is, which the next launch tries again rather than deleting.
    """
    try:
        if not path.is_file() or path.stat().st_size == 0:
            return None
    except OSError:
        return None
    extension = path.suffix.lstrip(".") or "mp4"
    for folder in (setup_desktop.load_recording_folder, _recovered_folder):
        try:
            destination = _unused_recording_path(folder(), extension)
            _move_whole(path, destination)
            return destination
        except (OSError, ValueError) as exc:
            log.note(f"Note: {path} could not be kept in a recordings folder: {exc}")
    return path


def _sweep_recording_temp_dir() -> list[Path]:
    """Delete what is certainly junk from `_recording_temp_dir()`, and return
    the recordings left in it.

    Called once, at `AppController` construction, before anything else
    runs -- only one recording is ever active at a time and this process
    wasn't running a moment ago, so anything already there is necessarily
    left over, not a live recording something else still needs. What is
    left over is not all junk, though: a recording snipux died in the middle
    of, or could not save, is the only copy of it there is. Those are
    returned for `AppController.recover_leftover_takes`.

    Never raises. It runs before there is a tray to say anything from, and a
    file that will not go away is no reason for snipux not to start.
    """
    kept: list[Path] = []
    try:
        directory = _recording_temp_dir()
        leftovers = sorted(directory.iterdir())
    except OSError as exc:
        log.note(f"Note: the recording folder could not be tidied: {exc}")
        return kept
    try:
        copied = sorted((directory / _COPIED_FOLDER).iterdir())
    except OSError:
        copied = []
    for leftover in [*copied, *leftovers]:
        try:
            if not leftover.is_file():
                continue
            marker = leftover.with_name(leftover.name + _DISCARDED_SUFFIX)
            if leftover.name.endswith(_DISCARDED_SUFFIX):
                leftover.unlink(missing_ok=True)
            elif (
                leftover.parent.name == _COPIED_FOLDER
                or marker.exists()
                or leftover.stat().st_size == 0
                or leftover.name.endswith(_JOIN_LEFTOVERS)
            ):
                leftover.unlink(missing_ok=True)
            else:
                kept.append(leftover)
        except OSError as exc:
            log.note(f"Note: {leftover} could not be deleted: {exc}")
    return kept


@dataclass
class _GifLanding:
    """One recording on its way to being a GIF, and what is left to say
    when it is. `source` is the only copy of the recording until then."""

    exporter: FfmpegExporter
    source: Path
    destination: Path
    elapsed: str
    reason: str | None


class _TakeRecovery(QObject):
    """Moves recordings a previous run left behind, off the UI thread: the
    move is a copy whenever the two folders are on different disks, and
    nothing at startup should wait for gigabytes."""

    done = pyqtSignal(list)         # where each one was put

    def __init__(self, leftovers: list[Path]):
        super().__init__()
        self._leftovers = leftovers

    def start(self) -> None:
        # Not a daemon: quitting waits for a copy in progress.
        threading.Thread(target=self.run, name="snipux-recover").start()

    def run(self) -> None:
        """Worker thread. Never touches a widget."""
        recovered = []
        for path in self._leftovers:
            try:
                folder = _recovered_folder()
                folder.mkdir(parents=True, exist_ok=True)
                # Dated by when it was recorded, not by this launch, and
                # never through the Settings pattern: a name that says
                # nothing of where it came from would not be recognised.
                recorded = datetime.datetime.fromtimestamp(path.stat().st_mtime)
                stem = f"Recovered recording {recorded:%Y-%m-%d %H-%M-%S}"
                destination = folder / f"{stem}{path.suffix}"
                number = 2
                while destination.exists():
                    destination = folder / f"{stem} ({number}){path.suffix}"
                    number += 1
                _move_whole(path, destination)
                recovered.append(destination)
            except (OSError, ValueError, OverflowError) as exc:
                # Left where it is, for the next launch to try again.
                log.note(f"Note: {path} could not be recovered: {exc}")
        try:
            self.done.emit(recovered)
        except RuntimeError:
            # Quit while it ran; there is no one left to tell.
            pass


# design.PACKAGE_DIR (SNX-96) rather than a second Path(__file__)-based
# guess: it already knows the difference between a source checkout/pip
# install and a PyInstaller bundle, and this logo ships inside the bundle
# the same way the rest of design/ does.
_LOGO_DIR = design.PACKAGE_DIR / "design" / "logo"


def load_app_icon() -> QIcon:
    """Build a multi-resolution QIcon from the vendored
    `design/logo/snipux-<size>.png` files -- the same PNGs
    `setup_desktop.install_icons()` copies into the user's hicolor icon
    theme. Adding every size lets Qt pick the closest match itself for
    whatever the tray, window titlebar, or Alt-Tab switcher asks for,
    rather than scaling a single pixmap up or down.

    Falls back to the small drawn placeholder this used to always be when
    the artwork directory is missing or none of the files in it load as a
    real image -- SNX-81's acceptance criterion is that a broken or
    absent icon must not stop the tray (and the whole resident process)
    from starting, the same "a failure must not stop the rest" rule
    CLAUDE.md states for capture backends, applied here.
    """
    icon = QIcon()
    if _LOGO_DIR.is_dir():
        for path in sorted(_LOGO_DIR.glob("snipux-*.png")):
            icon.addFile(str(path))

    if icon.isNull():
        pixmap = QPixmap(32, 32)
        pixmap.fill(QColor(60, 110, 200))
        return QIcon(pixmap)
    return icon


# The tray renders at one small size regardless of how many resolutions
# `icon` carries -- unlike the taskbar/window-switcher use `load_app_icon`'s
# own docstring is about -- so a single fixed size is representative enough
# to paint the recording dot onto.
_TRAY_ICON_PIXMAP_SIZE = 64


def _build_recording_tray_icon(icon: QIcon) -> QIcon:
    """Derive the "recording" tray icon from the idle one: the same
    artwork with a filled dot painted over it, in
    `design.tokens.Color.DANGER_SOLID` -- the same red `overlay.py`'s own
    "Clear ink" button already uses for its danger/alert state (there as
    the translucent `DANGER_BG`; this dot needs it opaque, hence the
    sibling token -- see `DANGER_SOLID`'s own comment in tokens.py), rather
    than inventing a new colour.

    Built once, in `AppController.__init__`, and swapped for the idle icon
    (`self._idle_tray_icon`) whenever a recording starts/stops -- not
    redrawn per recording.
    """
    base = icon.pixmap(_TRAY_ICON_PIXMAP_SIZE, _TRAY_ICON_PIXMAP_SIZE)
    pixmap = QPixmap(base)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(design.color("DANGER_SOLID"))
    diameter = round(pixmap.width() * 0.42)
    painter.drawEllipse(
        pixmap.width() - diameter, pixmap.height() - diameter, diameter, diameter
    )
    # Closed before the QIcon below reads the pixmap -- never leave a
    # QPainter open across a read of the pixmap it is painting, per
    # CLAUDE.md.
    painter.end()

    return QIcon(pixmap)


def _screen_for(rect: QRectF | None, geometries: list[QRectF]) -> QRectF | None:
    """The monitor a recording of `rect` belongs to, or None if there are
    no geometries to choose from.

    Chosen by the recorded area's centre so a recording on a second
    display gets its pill on that display, rather than on whichever
    monitor happens to come first. `rect is None` is a full-screen
    recording, which has no centre worth testing -- the first geometry
    (the primary screen, in the order Qt reports them) is the answer.

    A rect spanning two monitors, or one whose centre lands in the gap
    between two non-adjacent ones, falls back to the union of them all:
    the only rect guaranteed to contain the recorded area.
    """
    if not geometries:
        return None
    if rect is None:
        return geometries[0]
    centre = rect.center()
    for geometry in geometries:
        if geometry.contains(centre):
            return geometry
    union = geometries[0]
    for geometry in geometries[1:]:
        union = union.united(geometry)
    return union


def _place_recording_hud(
    rect: QRectF | None,
    geometries: list[QRectF],
    hud_size: QSize,
    margin: float = 12.0,
) -> QRect | None:
    """Find a spot for the recording bar: centred under the region, the
    way the stills bar sits under its selection, and top-centre of the
    region's screen when there is no room below it.

    Under the region because that is where the stills bar is, and the two
    are one surface changing state (the flow handoff's rule 1). It spent a
    while top-centre instead -- docs/design/flow/divergences.md 4 has the
    history -- on the grounds that once the overlay closed, a bar under a
    mid-screen region floated with nothing to belong to. But the region
    stays drawn from arming to Stop: the overlay frames it while it can be
    reframed, and `RegionFrame` outlines it once it is rolling. And a bar
    that stayed top-centre while the region it belonged to was dragged
    around below it was reported as the thing to fix: "the controls should
    follow the region no like how screenshotting works?"

    Staying clear of `rect` is what keeps the bar out of the recording
    itself, so every candidate is checked against it, and against the
    desktop's own chrome. `None` means nothing fits and the caller shows no
    bar.

    `rect is None` (a full-screen recording) still gets a placement:
    arming needs a visible Start for a full-screen recording too, and
    `_show_recording_chrome` takes the bar down at the moment recording
    actually begins -- the first moment it could contaminate anything.
    """
    screen = _screen_for(rect, geometries)
    if screen is None:
        return None

    # The desktop's own chrome -- a top bar, a dock, a taskbar -- paints
    # over an always-on-top window regardless of what that window thinks it
    # covers, the same thing `OverlayWindow._usable_area` insets its chrome
    # for. Without it the bar sat at y=12 on a GNOME primary monitor,
    # underneath a 32px shell bar: created, positioned, shown, and
    # invisible. A bar put below the recorded area could land under a
    # bottom dock the same way.
    usable = _usable_area_for(screen)
    width, height = hud_size.width(), hud_size.height()

    def centred_on(centre_x: float) -> float:
        # Clamped in from the monitor's edges, as the stills bar is, so a
        # region against one edge keeps its bar on the screen.
        x = centre_x - width / 2
        return min(max(x, usable.left() + margin), usable.right() - margin - width)

    candidates = []
    if rect is not None:
        candidates.append(QRectF(
            centred_on(rect.center().x()),
            rect.bottom() + design.tokens.FlowMetric.BAR_OFFSET_Y,
            width, height,
        ))
    candidates.append(QRectF(centred_on(usable.center().x()), usable.top() + margin, width, height))

    for candidate in candidates:
        if not usable.contains(candidate):
            continue
        if rect is not None and candidate.intersects(rect):
            continue
        return QRect(round(candidate.x()), round(candidate.y()), width, height)

    # Nothing fits beside the recorded area on its own screen, which is the
    # ordinary case for recording a whole monitor: top-centre is inside it
    # and "below" falls off the bottom. A second monitor is then the best
    # home there is -- it is guaranteed unfilmed, because only one screen
    # is being recorded, and the bar is the only visible Stop there is.
    #
    # Without this a full-monitor recording had no Stop button at all, and
    # was reported exactly that way: "theres no way to stop the recording,
    # i dont even see the recording button".
    for other in other_screens_nearest_first(screen, geometries, rect):
        other_usable = _usable_area_for(other)
        x = min(max(other_usable.center().x() - width / 2, other_usable.left()),
                other_usable.right() - width)
        candidate = QRectF(x, other_usable.top() + margin, width, height)
        if other_usable.contains(candidate) and not (
            rect is not None and candidate.intersects(rect)
        ):
            return QRect(round(candidate.x()), round(candidate.y()), width, height)
    return None


def _usable_area_for(screen: QRectF) -> QRectF:
    """`screen` minus what the desktop's own chrome reserves along its edges.

    Resolved through `QGuiApplication.screenAt` so the platform seam can
    answer for the right monitor -- and the whole of `screen` whenever it
    cannot be identified, the same direction `OverlayWindow` takes: the cost
    of being wrong is a bar placed where the shell may cover it, never one
    drawn into a recording.
    """
    found = QGuiApplication.screenAt(screen.center().toPoint())
    if found is None:
        return QRectF(screen)
    try:
        margins = platform.current.reserved_margins(found)
    except Exception:  # noqa: BLE001 - chrome placement, never worth raising for
        return QRectF(screen)
    return screen.marginsRemoved(
        QMarginsF(margins.left(), margins.top(), margins.right(), margins.bottom())
    )


def build_default_registry() -> BackendRegistry:
    """Construct the `BackendRegistry` the real app uses.

    Delegates to the platform seam (SNX-86) rather than branching on
    `detect_session_type()` here itself -- `platform.current` already knows
    what it can capture with (Linux's own Wayland/X11/both selection lives
    in `platform.linux.LinuxPlatform.build_capture_registry`; a platform
    with nothing implemented yet, like Windows or macOS, answers with a
    registry that says so rather than an empty one or a raised error).
    """
    return platform.current.build_capture_registry()


def geometry_provider_classes() -> tuple[type, ...]:
    """The real providers `build_default_geometry_provider` tries, in order.

    Its own function so the list has one home. `tests/test_capture.py`
    checks that every class named here answers everything `overlay.py`
    calls on a provider -- these duck-type `GeometryProvider`, so its
    defaulted methods never reach them -- and a provider added here is
    checked without anyone remembering to add it there too. Built on each
    call rather than held as a module constant, so a test that monkeypatches
    one of these names is still the class that gets tried.
    """
    return (
        HyprlandWindowGeometryProvider,
        X11WindowGeometryProvider,
        XwininfoWindowGeometryProvider,
        WindowsWindowGeometryProvider,
    )


def build_default_geometry_provider() -> GeometryProvider:
    """Construct the `GeometryProvider` the real app uses for window mode.

    Tried in order, the same way capture backends are: Hyprland IPC on its
    Wayland session, then `wmctrl` first for
    its curated window list, then `xwininfo` (x11-utils, which a GNOME
    session already has) so a stock Ubuntu without `wmctrl` still gets
    Window mode instead of silently falling back to Region, then
    `WindowsWindowGeometryProvider` (SNX-90), which answers unconditionally
    on `win32` since Windows has no "no client may enumerate other
    windows" restriction to work around in the first place. Wayland, or a
    machine with none of the above, gets `UnsupportedGeometryProvider` and
    degrades to plain rectangle dragging exactly as it does without a
    provider at all. The choice is made here rather than in overlay.py so
    overlay.py never needs to import anything platform-specific — per
    CLAUDE.md, platform-specific code stays confined to capture.py, and
    app.py is already the place that picks between platform-specific
    implementations for `registry`.
    """
    for provider_class in geometry_provider_classes():
        provider = provider_class()
        if provider.is_available():
            return provider
    return UnsupportedGeometryProvider()


# `PATH` sits outside `_build_parser()`'s mutually exclusive group --
# argparse has no way to add a positional to one -- so `main()` checks it
# against every one of the group's own flags by hand. One place, so a flag
# added to the group later can't be forgotten here. The editor flags
# are the exception, and are not listed: a desktop entry's `Exec` passes
# the file it was opened with after them.
_ACTION_FLAGS = (
    ("list_backends", "--list-backends"),
    ("snip", "--snip"),
    ("settings", "--settings"),
    ("history", "--history"),
    ("quit", "--quit"),
    ("setup", "--setup"),
    ("remove", "--remove"),
    ("update", "--update"),
)


def editor_for(path: Path) -> str:
    """Which editor opens `path`: "video" for a recording, "image" for
    anything else -- `QImageReader` is what then decides whether it really
    is one.
    """
    if path.suffix.lower() in design.tokens.EDITOR_RECORDING_SUFFIXES:
        return "video"
    return "image"


def unopenable_reason(path: Path) -> str | None:
    """Why `snipux PATH` cannot open `path`, or None when it can.

    Asked in the launching process, before anything is forwarded, so a
    typo in a terminal is answered in that terminal rather than as a
    balloon from a resident the user may not know is running.
    """
    if not path.is_file():
        return f"{path} does not exist."
    if editor_for(path) == "video" or QImageReader(str(path)).canRead():
        return None
    return f"{path.name} is not an image or a recording Snipux can open."


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="snipux",
        description="Snip, annotate and record your screen -- a Snipping Tool "
        "workalike for Linux and Windows.",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--list-backends",
        action="store_true",
        help="print each registered capture and recording backend's name, "
        "availability, and reason if unavailable -- the way to ask whether "
        "this machine can snip and whether it can record, which are "
        "separate questions with separate answers",
    )
    group.add_argument(
        "--snip",
        action="store_true",
        help="ask an already-running Snipux instance to start a capture, "
        "starting one first if none is running yet (for binding to a "
        "key such as Print Screen)",
    )
    group.add_argument(
        "--settings",
        action="store_true",
        help="open the Settings window -- asking an already-running Snipux "
        "instance to raise its own if there is one, starting one first if "
        "not (same rule --snip follows). The way in on a machine with no "
        "tray icon, e.g. stock GNOME without the AppIndicator extension",
    )
    group.add_argument(
        "--history",
        action="store_true",
        help="show what Snipux recently copied and saved -- the tray's Show "
        "history, for a desktop with no tray icon",
    )
    group.add_argument(
        "--quit",
        action="store_true",
        help="stop the Snipux that is running. Does nothing when none is",
    )
    group.add_argument(
        "--editor",
        action="store_true",
        help="open the editor window, to open or drop a screenshot or a "
        "recording into -- or, with PATH, open PATH -- asking an "
        "already-running Snipux instance to do it if there is one (same "
        "rule --snip follows)",
    )
    # From when there were two editors. Not listed, but shortcuts and file
    # associations made then still pass them.
    group.add_argument("--image-editor", action="store_true", help=argparse.SUPPRESS)
    group.add_argument("--video-editor", action="store_true", help=argparse.SUPPRESS)
    group.add_argument(
        "--setup",
        action="store_true",
        help="install desktop integration for this installed copy of "
        "Snipux -- no repository checkout needed. On Linux: the desktop "
        "entry, the autostart entry and the GNOME shortcut. On Windows: a "
        "Start Menu shortcut, a Startup entry and the registered hotkey. "
        f"The shortcut is {setup_desktop.DEFAULT_SHORTCUT} unless "
        "--shortcut says otherwise",
    )
    group.add_argument(
        "--remove",
        action="store_true",
        help="undo everything --setup did -- the desktop/Start Menu entry, "
        "autostart entry, installed icons and bound shortcut -- and delete "
        "Snipux's settings, watermark image and logs. Your snips, recordings "
        "and Hide sensitive word list are kept. Run this before `pipx "
        "uninstall snipux` so nothing else is left behind",
    )
    group.add_argument(
        "--update",
        action="store_true",
        help="fetch and install the newest Snipux from PyPI, then report "
        "what to restart -- the same pip command the README gives, without "
        "anyone having to keep a URL",
    )
    # Outside the mutually exclusive group above -- argparse has no way to
    # put a positional in one -- so `main()` checks it against the group's
    # own flags by hand, right after parsing, and errors the same way
    # `--shortcut` without `--setup` already does below.
    parser.add_argument(
        "path",
        nargs="?",
        metavar="PATH",
        help="open this file in its editor -- a recording (.mp4, .webm, "
        ".mkv, .mov) in the player, an image in the review window with the "
        "full toolbar -- forwarded to an already-running Snipux instance the way --snip "
        "already is, starting one first if none is running yet",
    )
    # Outside the mutually exclusive group above: this modifies --setup
    # rather than being an action of its own.
    parser.add_argument(
        "--shortcut",
        metavar="ACCELERATOR",
        help="with --setup, bind this accelerator instead of the default "
        f"{setup_desktop.DEFAULT_SHORTCUT}, and remember it so later "
        "--setup runs (every install.sh does one) keep it. Either "
        "spelling is accepted -- the readable 'Super+Shift+X' or "
        "gsettings' '<Super><Shift>x' -- since normalise_shortcut() "
        "reduces both to the same canonical form",
    )
    return parser


def _print_backends(registry, heading: str | None = None) -> None:
    """Print one registry's backends. `registry` is a `BackendRegistry` or
    a `RecorderRegistry` -- this only needs `__len__`/`__iter__` and the
    name/availability trio both already satisfy, so recording backends are
    reportable without a second copy of this.
    """
    if heading is not None:
        print(heading)
    if len(registry) == 0:
        # An empty registry is expected today (no real backends exist yet),
        # but the output must never be silently empty in a way that looks
        # like a bug.
        print("no backends registered")
        return
    for backend in registry:
        if backend.is_available():
            print(f"{backend.name()}: available")
        else:
            reason = backend.unavailable_reason()
            if reason:
                print(f"{backend.name()}: unavailable ({reason})")
            else:
                print(f"{backend.name()}: unavailable")


# Where `--update` installs from. `main` rather than a release tag: there
# are no tagged releases, and this is the same URL the README hands out, so
# the two cannot describe different things.
# What `--update` installs. The package name, not a URL: snipux is on PyPI,
# so pip resolves the newest release itself. This also fixes what the long
# GitHub archive URL could not -- pip compares the published version against
# the installed one, so an update that is already current says so instead of
# re-downloading Qt to land the same code.
UPDATE_TARGET = "snipux"


def run_update(runner=None, *, opener=None, temp_dir: Path | None = None) -> int:
    """`snipux --update`: install the newest Snipux over this one.

    Exists because the alternative was asking people to keep a
    seventy-character URL somewhere they could find it again. The command
    it runs is exactly what the README documents -- it is not a second
    update mechanism, it is the same one with something memorable in front
    of it.

    `sys.executable -m pip`, never a bare `pip`: the interpreter running
    Snipux is by definition the environment Snipux is installed into, and a
    `pip` on PATH may well belong to a different one -- which would report
    a cheerful success and upgrade nothing the user is running.

    `--upgrade` and not `--force-reinstall`. Both would fetch the newer
    code; only the first leaves the dependencies alone, and forcing would
    re-download the whole of Qt on every update.

    Someone installed from the old GitHub archive URL is upgraded onto the
    PyPI package by this: same distribution name, so pip replaces it in
    place rather than leaving two.

    Refuses outright in a PyInstaller build, where `sys.executable` is
    snipux.exe rather than an interpreter: `-m pip` would fail there with
    something unreadable, and a frozen build is replaced by downloading a
    new one, not by pip.

    An AppImage in a folder it can write to is the exception among the
    frozen builds: it replaces itself (`_update_appimage`), the same way
    the tray's Update item does.

    `runner` is the subprocess call, injected so the tests can assert on
    the command without this actually reaching the network or the
    filesystem; `opener` and `temp_dir` are the same for the AppImage
    route's two requests and its download folder.
    """
    if platform.is_linux() and platform.current.update_asset_name(__version__):
        return _update_appimage(opener, temp_dir)

    if getattr(sys, "frozen", False):
        # Three standalone builds now, and each is replaced differently --
        # telling a Linux user to download snipux.exe is worse than saying
        # nothing. $APPIMAGE is AppRun's own marker for the AppImage case
        # (setup_desktop.find_console_script() reads it for the same
        # reason); anything else frozen on Linux came from the .deb, which
        # is the one route with a package manager to hand the file to.
        if os.environ.get("APPIMAGE"):
            # Reached only by an AppImage that cannot replace itself: one
            # in a folder this user may not write to.
            replacement = (
                "This AppImage is in a folder Snipux cannot write to, so "
                "update it the way it was installed, or download the newest "
                "Snipux AppImage from the Releases page."
            )
        elif platform.is_linux():
            replacement = (
                "Download the newest snipux .deb and install it over this "
                "one: sudo apt install ./snipux_<version>_amd64.deb"
            )
        else:
            replacement = (
                "Download the newest snipux.exe and run it -- it replaces "
                "this copy."
            )
        print(f"This is a standalone build, which pip cannot update. {replacement}")
        return 1

    command = [sys.executable, "-m", "pip", "install", "--upgrade", UPDATE_TARGET]
    print(f"Updating {UPDATE_TARGET} from PyPI")
    run = runner if runner is not None else subprocess.call
    try:
        code = run(command)
    except OSError as exc:
        # No pip, or an interpreter that cannot be re-executed. A step-level
        # note, not a traceback, the same way every other thing that cannot
        # run in this file reports itself.
        print(f"Could not run pip: {exc}")
        return 1

    if code != 0:
        print("Update failed -- nothing was changed.")
        return code

    print(
        "Updated. Quit Snipux from the tray and press your capture shortcut "
        "to start the new version."
    )
    return 0


def _update_appimage(opener=None, temp_dir: Path | None = None) -> int:
    """`snipux --update` from an AppImage: the tray's Update item, from a
    terminal. Asks what the newest release is, downloads its AppImage,
    checks it against the SHA-256 the release published, and puts it where
    this one is.

    It does not restart the snipux that is running. That one is a
    different process, it may be in the middle of a recording, and nothing
    in its protocol asks it to quit -- so this says to restart it, exactly
    as the pip route below does.
    """
    release = updates.fetch_latest_release(opener)
    if release is None:
        print("Could not check for updates. Try again when you are online.")
        return 1
    if not updates.is_newer(release.version, __version__):
        print(f"Snipux {__version__} is the newest version.")
        return 0

    asset = platform.current.update_asset_name(release.version)
    url = release.asset(asset) if asset else None
    if url is None:
        print(
            f"Snipux {release.version} is available, but it has no AppImage "
            "for this machine. "
            f"{platform.current.manual_update_hint(release.version)}"
        )
        return 1
    sha256 = release.sha256(asset)
    if sha256 is None:
        print(
            f"Snipux {release.version} cannot be verified from here, so it "
            "was not downloaded. Install it from the Releases page."
        )
        return 1

    print(f"Downloading Snipux {release.version}…")
    updates.remove_old_downloads(temp_dir)
    destination = updates.new_download_dir(temp_dir) / asset
    result = updates.download(url, destination, opener, sha256=sha256)
    if result is updates.DownloadResult.MISMATCHED:
        print(
            "The update that was downloaded is not the file Snipux published, "
            "so it was not installed. Try again, or install it from the "
            "Releases page."
        )
        return 1
    if result is not updates.DownloadResult.WRITTEN:
        print("Could not download the update. Try again when you are online.")
        return 1

    try:
        installed = platform.current.install_update(destination)
    except platform.UpdateError as exc:
        print(exc)
        return 1
    if not installed:
        print("Could not install the update. Install it from the Releases page.")
        return 1
    print(
        f"Updated to Snipux {release.version}. Quit Snipux from the tray and "
        "open it again to start the new version."
    )
    return 0


def main(
    argv: list[str] | None = None,
    registry: BackendRegistry | None = None,
    transport: "Transport | None" = None,
    recorder_registry=None,
) -> int:
    """CLI entry point. Accepts an optional `registry` to stay testable
    without needing real backend availability on the machine running the
    tests, and an optional `transport` (same DI shape) for `--snip`.

    `recorder_registry` is the same DI shape again, for `--list-backends`.
    Injected rather than always built from `platform.current` so the tests
    below assert against backends they name themselves -- SNX-126's rule,
    that a test must not pass or fail by what the machine running it
    happens to have.
    """
    if argv is None:
        argv = sys.argv[1:]

    parser = _build_parser()

    if not argv:
        # No arguments: nothing to capture with yet (no overlay, no real
        # backends), so print usage and exit cleanly rather than doing
        # nothing silently or trying to launch a display.
        parser.print_help()
        return 0

    args = parser.parse_args(argv)

    if args.shortcut is not None and not args.setup:
        parser.error("--shortcut only means anything alongside --setup")

    if args.path is not None:
        for dest, flag in _ACTION_FLAGS:
            if getattr(args, dest):
                parser.error(f"argument PATH: not allowed with argument {flag}")

    if args.setup:
        # No registry/transport involved -- unlike --snip and the default
        # resident path, this never touches capture backends or a display,
        # so it's handled before either is ever built.
        #
        # Routed through the platform seam (snipux/platform/) rather than
        # calling setup_desktop directly: that used to be the only real
        # implementation (Windows/macOS both raised), so going through the
        # seam would have turned every `--setup` run during Windows-hosted
        # development into a crash. Windows now has its own real
        # implementation (SNX-92), so this reaches it instead of writing
        # meaningless `.desktop`/gsettings state under fake XDG paths on a
        # non-Linux host. macOS still raises `UnimplementedPlatformError`
        # naming itself and the operation -- the documented, intended
        # behaviour for a platform seam with nothing behind it yet (see
        # `snipux/platform/__init__.py`), not a regression this introduces.
        return platform.current.install_desktop_integration(shortcut=args.shortcut)

    if args.remove:
        # Same reasoning as --setup above: --remove only deletes what
        # --setup wrote, so it has no more use for a registry or a display
        # than --setup did.
        return platform.current.remove_desktop_integration()

    if args.update:
        # Display-free, like --setup/--remove above, and handled before any
        # registry or transport is built.
        return run_update()

    if args.snip:
        # Forward to an already-resident instance when there is one. When
        # there isn't, this call's own try_claim() just became the primary
        # -- and, unlike before, it stays that way: it becomes the resident
        # instance itself and shows the overlay immediately, the same as if
        # it had forwarded to one that was already running. Abandoning the
        # claim here (the previous behaviour) is what made Super+Shift+S
        # depend on invisible state the user has no way to see (SNX-53):
        # nothing starts a resident instance on its own, so the very first
        # press after login -- or after any crash -- did nothing at all,
        # silently, because whoever pressed it had no way to know one
        # wasn't already running.
        if transport is None:
            transport = QLocalSocketTransport()
        # Before try_claim(), never after -- see `_ensure_qapplication`.
        # This is the path that becomes resident when nothing is running
        # yet, so it needs the same ordering `run_resident_app` does.
        _ensure_qapplication()
        if transport.try_claim():
            if registry is None:
                registry = build_default_registry()
            return _become_resident(registry, transport, start_capture_immediately=True)
        transport.send_snip_request()
        return 0

    if args.settings:
        # SNX-78: the same forward-or-become-resident shape as --snip just
        # above, and for the same reason -- a standalone Settings window in
        # its own short-lived process could not rebind a live Windows
        # `RegisterHotKey` registration (that belongs to the one process
        # that is actually resident), and would just be a second,
        # disconnected window next to a GNOME session's already-running
        # instance. Reaching the one process that actually owns the tray
        # (or becoming it, if none is running yet) is what lets Save take
        # effect without a restart on every platform, not just GNOME's.
        if transport is None:
            transport = QLocalSocketTransport()
        _ensure_qapplication()
        if transport.try_claim():
            if registry is None:
                registry = build_default_registry()
            return _become_resident(registry, transport, open_settings_immediately=True)
        transport.send_settings_request()
        return 0

    if args.history:
        if transport is None:
            transport = QLocalSocketTransport()
        _ensure_qapplication()
        if transport.try_claim():
            if registry is None:
                registry = build_default_registry()
            return _become_resident(registry, transport, open_history_immediately=True)
        return _report_delivery(transport.send_history_request())

    if args.quit:
        # Never claims: asking for a Snipux to stop must not start one.
        if transport is None:
            transport = QLocalSocketTransport()
        _ensure_qapplication()
        delivery = transport.send_quit_request()
        if delivery is Delivery.UNREACHABLE:
            print("Snipux is not running.")
            return 0
        return _report_delivery(delivery)

    editor = (
        "video" if args.video_editor
        else "image" if args.editor or args.image_editor
        else None
    )
    if editor is not None and args.path is None:
        # Same forward-or-become-resident shape as --settings above: the
        # editor opens in the one process that owns the tray, next to every
        # other window it has open.
        if transport is None:
            transport = QLocalSocketTransport()
        _ensure_qapplication()
        if transport.try_claim():
            if registry is None:
                registry = build_default_registry()
            return _become_resident(registry, transport, open_editor_immediately=editor)
        return _after_delivery(transport.send_editor_request(editor))

    if args.path is not None:
        # Same forward-or-become-resident shape as --snip/--settings above,
        # for the same reason: an image opened in its own short-lived
        # process would just be a second, disconnected review window next
        # to whatever is already running, rather than living alongside
        # every other snip that instance has open.
        #
        # Made absolute here, before it travels anywhere -- the resident
        # (or the process that becomes it) may not share this one's working
        # directory.
        target = Path(os.path.abspath(args.path))
        if transport is None:
            transport = QLocalSocketTransport()
        _ensure_qapplication()
        reason = unopenable_reason(target)
        if reason is not None:
            print(f"snipux: {reason}", file=sys.stderr)
            return 1
        if transport.try_claim():
            if registry is None:
                registry = build_default_registry()
            return _become_resident(registry, transport, open_path_immediately=target)
        return _after_delivery(transport.send_open_request(target), path=target)

    if registry is None:
        registry = build_default_registry()

    if args.list_backends:
        _print_backends(registry, heading="capture backends:")
        if recorder_registry is None:
            recorder_registry = platform.current.build_recording_registry()
        print()
        _print_backends(recorder_registry, heading="recording backends:")
        return 0

    parser.print_help()
    return 0


# -- resident app: single instance, tray icon, capture -> overlay --------
#
# Kept separate from main() above rather than repurposing bare `main([])`
# for this: main() is pinned by the tests above to an immediate,
# display-free return for every path except `--snip` becoming primary
# (which needs this same resident machinery -- see `_become_resident()`
# below), and repurposing all of main() for it would break the other,
# still-immediate paths' tests. `__main__.py` dispatches to
# `run_resident_app()` only when invoked with no arguments.


class Delivery(Enum):
    """What became of a request that expects the resident's ack."""

    ACKNOWLEDGED = "acknowledged"
    # Read and hung up on, with no ack: a resident from before the editors.
    IGNORED = "ignored"
    # Connected, never answered: a resident whose event loop is busy. It has
    # the request, and will act on it.
    NO_ANSWER = "no answer"
    # Not even connected: the resident went away after try_claim() saw it.
    UNREACHABLE = "unreachable"


class Transport(ABC):
    """Single-instance coordination and minimal cross-process signaling.

    Same DI shape the codebase already uses for `BackendRegistry` (main's
    `registry` param) and `GeometryProvider` (overlay.py) — a real
    implementation for production, a fake one for tests, both satisfying
    this shape and injected rather than constructed internally.
    """

    @abstractmethod
    def try_claim(self) -> bool:
        """Attempt to become the primary (resident) instance.

        Returns True if this call is now the primary instance, False if
        another instance already holds that role. Raises `ClaimError` when
        neither is true: nothing answers, and this call cannot listen.
        """

    @abstractmethod
    def send_snip_request(self) -> None:
        """Ask the primary instance to run a capture. Called by a
        non-primary launch, after its own `try_claim()` returned False.
        """

    @abstractmethod
    def send_settings_request(self) -> None:
        """Ask the primary instance to raise its Settings window (SNX-78).
        Same shape as `send_snip_request`, and for the same reason: a
        `--settings` launch that found an instance already resident hands
        the request to it rather than opening a second, disconnected
        window that could never rebind that instance's own live hotkey
        registration.
        """

    @abstractmethod
    def send_open_request(self, path: Path) -> Delivery:
        """Ask the primary instance to open `path` in its editor. Same
        shape as `send_snip_request`/`send_settings_request`, for the same
        reason: `path` is opened by whichever instance is actually resident,
        not by this short-lived one.
        """

    @abstractmethod
    def send_editor_request(self, editor: str) -> Delivery:
        """Ask the primary instance to open an empty editor, "image" or
        "video" -- `snipux --editor`, or one of the two flags it replaced,
        with no file.
        """

    @abstractmethod
    def send_history_request(self) -> Delivery:
        """Ask the primary instance to show its history -- `--history`."""

    @abstractmethod
    def send_quit_request(self) -> Delivery:
        """Ask the primary instance to quit -- `--quit`, and the only way to
        on a desktop with no tray icon. `Delivery.UNREACHABLE` when there is
        none, which is why this is not preceded by a `try_claim()`.
        """

    @abstractmethod
    def listen(
        self,
        on_snip_request: Callable[[], None],
        on_settings_request: Callable[[], None],
        on_open_request: Callable[[Path], None],
        on_editor_request: Callable[[str], None],
        on_history_request: Callable[[], None] | None = None,
        on_quit_request: Callable[[], None] | None = None,
    ) -> None:
        """Primary-instance only: call `on_snip_request` for every snip
        request, `on_settings_request` for every Settings request,
        `on_open_request` for every path, `on_history_request` and
        `on_quit_request` for those, and `on_editor_request` for every
        editor ("image" or "video"), that a later, non-primary launch
        forwards.
        """


    def release(self) -> None:
        """Primary-instance only: stop being it, so the next launch finds
        nobody answering and becomes the resident itself. What an update
        does just before starting the new version, which would otherwise
        hand this process a request and exit.

        Not abstract: a transport with nothing to let go of does nothing.
        `try_claim()` takes the role back.
        """


class ClaimError(RuntimeError):
    """No snipux answered, and this launch could not listen either, so
    nothing would ever hear a request. The message is for the user."""


def _cannot_listen_message(server_name: str) -> str:
    """Qt's own reason is "Unknown error 0" whether the folder is missing,
    read-only or too deep, so the message names the place instead."""
    place = handoff.listening_place(server_name)
    message = f"Snipux can't start: it could not listen at {place}."
    folder = os.path.dirname(place)
    if folder:
        message += (
            f" Check that {folder} exists, can be written to, and has a short"
            " path: a socket's full path must fit in 107 bytes. Snipux uses"
            " $TMPDIR for this when it is set, and $XDG_RUNTIME_DIR when not."
        )
    return message


class QLocalSocketTransport(Transport):
    """Real `Transport`, backed by `QtNetwork`'s `QLocalServer`/
    `QLocalSocket` bound to a well-known name, one per user.

    Not a new dependency: `QtNetwork` ships inside the `PyQt6` wheel
    alongside `QtCore`/`QtGui`/`QtWidgets`, the same way capture.py already
    reaches `QtGui` without declaring it separately.

    The protocol is one byte, or one byte plus a path: `_REQUEST_BYTE` means
    "take a snip", `_SETTINGS_REQUEST_BYTE` (SNX-78) means "raise the
    Settings window", `_OPEN_REQUEST_PREFIX` followed by a path (as
    `os.fsencode` gives it) means "open that path", and a connection that
    sends nothing is only asking whether anyone is home.

    That distinction is load-bearing, not ceremony. `try_claim()` probes by
    connecting, so when a bare connection *was* the request, every liveness
    check fired a capture on the resident -- including `--snip`'s own probe
    moments before its real request, which is why one keypress used to
    deliver two. Nothing worse than a duplicate happened only because
    `start_capture` ignores a request while an overlay is already open.
    """

    SERVER_NAME = handoff.SERVER_NAME
    _CONNECT_TIMEOUT_MS = 200
    _REQUEST_BYTE = handoff.SNIP_REQUEST
    _SETTINGS_REQUEST_BYTE = handoff.SETTINGS_REQUEST
    _OPEN_REQUEST_PREFIX = handoff.OPEN_REQUEST_PREFIX
    # For a connection that says nothing: a probe hangs up before it. Long
    # enough that a request which comes while the resident is busy is read
    # before its time is up.
    _READ_TIMEOUT_MS = 2000
    _ACK_WRITE_TIMEOUT_MS = 200

    def __init__(self, server_name: str = SERVER_NAME):
        self._server_name = server_name
        self._server: QLocalServer | None = None

    def try_claim(self) -> bool:
        if self._resident() is not None:
            # A live server answered: another instance already owns this
            # name.
            return False

        # No live server answered: become it. A stale socket file left
        # behind by a crashed previous instance persists on disk on Linux
        # after an unclean exit, and would otherwise make every future
        # try_claim() falsely report "already running" forever — so this
        # must run immediately before listen(), not deferred to shutdown,
        # which may never run on a crash.
        QLocalServer.removeServer(self._server_name)
        self._server = QLocalServer()
        if not self._server.listen(self._server_name):
            # Lost a race with another process's try_claim() landing
            # between our probe above and this listen() call — two presses
            # of the same keybinding in quick succession with nothing
            # running hit exactly this race. Whichever of us binds first
            # wins; the loser must report False, not True, or both would go
            # on to become primary and a second tray icon/overlay would
            # start. The winner is listening by now, so it answers.
            self._server = None
            if self._resident() is not None:
                return False
            # Nobody answered, before or after, and nothing here could
            # listen either -- a missing or unwritable temp folder, or a
            # path past a Unix socket's 107 bytes. Reporting False here
            # sent the request to nobody and exited 0: a shortcut that did
            # nothing, with nothing said anywhere.
            raise ClaimError(_cannot_listen_message(self._server_name))
        return True

    def release(self) -> None:
        if self._server is None:
            return
        # close() also removes the socket file, so the next launch does
        # not have to work out that it is stale.
        self._server.close()
        self._server = None

    def _resident(self) -> str | None:
        """The name a resident answers on: its own, or the one 1.4.1 and
        older listen on, which an upgrade leaves running."""
        for name in handoff.addresses(self._server_name):
            probe = QLocalSocket()
            probe.connectToServer(name)
            if probe.waitForConnected(self._CONNECT_TIMEOUT_MS):
                probe.disconnectFromServer()
                return name
        return None

    def _connect(self) -> QLocalSocket | None:
        for name in handoff.addresses(self._server_name):
            socket = QLocalSocket()
            socket.connectToServer(name)
            if socket.waitForConnected(self._CONNECT_TIMEOUT_MS):
                return socket
        return None

    def send_snip_request(self) -> None:
        self._send(self._REQUEST_BYTE)

    def send_settings_request(self) -> None:
        self._send(self._SETTINGS_REQUEST_BYTE)

    def send_open_request(self, path: Path) -> Delivery:
        return self._send_expecting_ack(handoff.ROUTED_OPEN_PREFIX + os.fsencode(str(path)))

    def send_editor_request(self, editor: str) -> Delivery:
        return self._send_expecting_ack(handoff.EDITOR_REQUESTS[editor])

    def send_history_request(self) -> Delivery:
        return self._send_expecting_ack(handoff.HISTORY_REQUEST)

    def send_quit_request(self) -> Delivery:
        return self._send_expecting_ack(handoff.QUIT_REQUEST)

    def _send_expecting_ack(self, payload: bytes) -> Delivery:
        """Send `payload` and tell a hang-up from silence. A resident from
        before the editors disconnects as soon as it has read, which ends
        the wait at once; one that is merely busy keeps the connection open
        and answers when its event loop comes back.
        """
        socket = self._connect()
        if socket is None:
            return Delivery.UNREACHABLE
        socket.write(payload)
        socket.waitForBytesWritten(self._CONNECT_TIMEOUT_MS)
        # Asked for first: on Windows the wait above can take the answer in as
        # well, and this one would then wait for a second.
        if socket.bytesAvailable() or socket.waitForReadyRead(
            int(handoff.ACK_TIMEOUT_S * 1000)
        ):
            replied = bytes(socket.read(len(handoff.ACK)))
            delivery = Delivery.ACKNOWLEDGED if replied == handoff.ACK else Delivery.IGNORED
        elif socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
            delivery = Delivery.NO_ANSWER
        else:
            delivery = Delivery.IGNORED
        socket.disconnectFromServer()
        return delivery

    def _send(self, payload: bytes) -> None:
        socket = self._connect()
        if socket is None:
            return
        socket.write(payload)
        # Flushed before disconnecting: this process exits the moment
        # `main()` returns, and an unflushed byte dies with it -- the
        # request would be sent, accepted, and silently empty.
        socket.waitForBytesWritten(self._CONNECT_TIMEOUT_MS)
        socket.disconnectFromServer()

    def listen(
        self,
        on_snip_request: Callable[[], None],
        on_settings_request: Callable[[], None],
        on_open_request: Callable[[Path], None],
        on_editor_request: Callable[[str], None],
        on_history_request: Callable[[], None] | None = None,
        on_quit_request: Callable[[], None] | None = None,
    ) -> None:
        if self._server is None:
            raise RuntimeError("listen() called before a successful try_claim()")

        def _serve(connection: QLocalSocket) -> None:
            # Driven by readyRead rather than a waitForReadyRead() inside
            # the newConnection slot: on Windows' named-pipe backend that
            # nested wait could miss bytes the client had already flushed,
            # so a launcher's editor request was hung up on unread and it
            # opened a second snipux instead.
            answered = False
            # A probe sends nothing; the timeout is what tells it apart from
            # a request and lets its connection go. Parented to the
            # connection, so it is deleted with it.
            timeout = QTimer(connection)
            timeout.setSingleShot(True)

            def answer() -> None:
                nonlocal answered
                if answered:
                    return
                answered = True
                # Nothing of this connection may call back into Python once
                # it is answered: a socket being torn down (the server with
                # it, at exit) still emits, onto a half-destroyed object.
                timeout.stop()
                connection.readyRead.disconnect(answer)
                connection.disconnected.disconnect(answer)
                timeout.timeout.disconnect(answer)
                received = connection.readAll().data()
                handle = self._recognise(
                    received, on_snip_request, on_settings_request, on_open_request,
                    on_editor_request, on_history_request, on_quit_request,
                )
                # Acked once recognised and before it is acted on: the
                # launcher is waiting, and opening a window takes a moment.
                if handle is not None and received[:1] in handoff.ACKED_REQUESTS:
                    connection.write(handoff.ACK)
                    connection.waitForBytesWritten(self._ACK_WRITE_TIMEOUT_MS)
                    # The launcher hangs up, having read it. Hanging up first
                    # throws away, on Windows, what it has not read yet, and
                    # it opened a second snipux. `deleteLater` is Qt's own
                    # and no call back into Python.
                    connection.disconnected.connect(connection.deleteLater)
                    timeout.timeout.connect(connection.deleteLater)
                    timeout.start(self._READ_TIMEOUT_MS)
                else:
                    connection.disconnectFromServer()
                    connection.deleteLater()
                if handle is not None:
                    handle()

            connection.readyRead.connect(answer)
            # A probe hangs up without sending; no need to wait it out.
            connection.disconnected.connect(answer)
            timeout.timeout.connect(answer)
            timeout.start(self._READ_TIMEOUT_MS)
            if connection.bytesAvailable():
                answer()

        server = self._server

        def _accept() -> None:
            while (connection := server.nextPendingConnection()) is not None:
                _serve(connection)

        server.newConnection.connect(_accept)

    def _recognise(
        self,
        received: bytes,
        on_snip_request: Callable[[], None],
        on_settings_request: Callable[[], None],
        on_open_request: Callable[[Path], None],
        on_editor_request: Callable[[str], None],
        on_history_request: Callable[[], None] | None = None,
        on_quit_request: Callable[[], None] | None = None,
    ) -> Callable[[], None] | None:
        """What `received` asks for, ready to run, or None for a probe or
        anything malformed -- which is then neither acted on nor acked."""
        if received.startswith(self._REQUEST_BYTE):
            return on_snip_request
        if received.startswith(self._SETTINGS_REQUEST_BYTE):
            return on_settings_request
        # `O` is what a launcher from before the editors sends.
        if received[:1] in (self._OPEN_REQUEST_PREFIX, handoff.ROUTED_OPEN_PREFIX) and received[1:]:
            path = Path(os.fsdecode(received[1:]))
            return lambda: on_open_request(path)
        for editor, request in handoff.EDITOR_REQUESTS.items():
            if received == request:
                return lambda: on_editor_request(editor)
        # The whole message, not its first byte: quitting is not something
        # to do for a request that only begins like one.
        if received == handoff.HISTORY_REQUEST:
            return on_history_request
        if received == handoff.QUIT_REQUEST:
            return on_quit_request
        return None


class AppController:
    """Owns the tray icon and the capture -> overlay wiring.

    Built to be testable without ever calling `QApplication.exec()`:
    nothing in `__init__` or its methods blocks, so `run_resident_app()` is
    a thin wrapper that constructs one of these and calls `.exec()`, and
    every test in test_app.py talks to the controller directly instead.
    """

    def __init__(
        self,
        registry: BackendRegistry,
        transport: Transport,
        monitor_geometries: list[QRectF] | None = None,
        geometry_provider: GeometryProvider | None = None,
        recorder_registry: RecorderRegistry | None = None,
        disk_usage: Callable[[str], object] = shutil.disk_usage,
    ):
        # Before anything else -- including the QApplication tweak right
        # below -- so a previous run of this same process that died
        # mid-recording never gets a chance to have its leftover temp file
        # mistaken for a live one by anything constructed after this line
        # (recording.md ticket 9).
        self._leftover_takes = _sweep_recording_temp_dir()
        self._take_recovery: _TakeRecovery | None = None

        # Must happen before any overlay window is ever shown. Without it,
        # Qt's default behavior quits the whole application the moment the
        # last visible window closes — exactly what happens the first time
        # an overlay is dismissed without ink, which would kill the
        # resident process on the very first dismissal instead of
        # returning it to idle.
        QApplication.instance().setQuitOnLastWindowClosed(False)

        # Constructor-injectable, defaulting to the real thing -- same
        # 'factory the test can swap' shape `WindowsRecorderBackend` already
        # uses for its Qt objects, so a test can fake low free space without
        # touching a real disk. See `_check_recording_disk_space`.
        self._disk_usage = disk_usage

        self._registry = registry
        self._transport = transport
        # None means "use real screen geometry"; tests inject synthetic
        # rects instead of depending on real screens under an offscreen
        # platform, mirroring the None -> "build the real thing" pattern
        # main() already uses for `registry`.
        self._monitor_geometries = monitor_geometries
        # Same None -> "build the real thing" pattern as `monitor_geometries`
        # above and `registry`/`transport` in main()/run_resident_app():
        # tests inject a fake provider directly instead of depending on a
        # real X11 session with wmctrl under an offscreen platform.
        self._geometry_provider = (
            geometry_provider
            if geometry_provider is not None
            else build_default_geometry_provider()
        )

        # Same None -> "build the real thing" pattern as `geometry_provider`
        # above, but a platform with nothing behind this seam yet (macOS
        # today) must not stop `AppController` from constructing at all --
        # the same "a failure must not stop the rest" rule
        # `run_first_launch_setup`'s own `UnimplementedPlatformError`
        # handling already follows for desktop integration, applied here.
        # `_recorder_registry` stays None in that case and the remembered
        # message is what `_on_recording_requested` reports later, rather
        # than raising out of `__init__` the moment a snip is actually
        # requested.
        self._recorder_registry: RecorderRegistry | None = None
        self._recorder_unavailable_message: str | None = None
        if recorder_registry is not None:
            self._recorder_registry = recorder_registry
        else:
            try:
                self._recorder_registry = platform.current.build_recording_registry()
            except platform.UnimplementedPlatformError as exc:
                self._recorder_unavailable_message = str(exc)

        # Ticket 8 (the recording HUD/stop path) reads this; this ticket
        # only writes it, as the seam ticket 8 needs.
        self._active_recording: tuple | None = None
        # Held on self, not the overlay -- see `_on_recording_requested`'s
        # own docstring for why: `_commit_selection`'s record branch closes
        # the overlay right after handing off the rect, and `closeEvent`
        # drops `AppController`'s own last reference to it (`_overlay =
        # None`) synchronously, in the same call. A timer that depended on
        # an `OverlayWindow` about to lose its last reference must not fire
        # reliably -- `DelayCountdown`'s own docstring flags this exact bug
        # for a different widget.
        self._recording_delay_timer: QTimer | None = None

        # (rect, delay, after, path) for a recording that has been chosen
        # but not yet started -- what the pill offers "Start recording"
        # for. Deliberately separate from `_active_recording`, which only
        # ever exists once a backend is genuinely running: keeping "chosen"
        # and "running" in one attribute is what made committing a
        # selection and beginning to record the same instant.
        self._armed_recording: tuple | None = None
        # Non-None exactly while the pre-recording countdown is running,
        # which is also how every other method here asks whether it is --
        # see `_stop_countdown_timer`. Parentless for the same reason as
        # `_recording_delay_timer` above.
        self._countdown_timer: QTimer | None = None
        self._countdown_remaining = 0

        # True for the whole duration of a `_stop_recording()` call, not
        # just around `backend.stop()` itself -- `WindowsRecorderBackend
        # .stop()` pumps `QApplication.processEvents()` while it blocks
        # (see its own `_wait_for_stopped()` docstring), which can dispatch
        # a second `WM_HOTKEY` (or a duplicate click on the HUD pill,
        # delivered by that same pumping) and re-enter either
        # `start_capture()` or the recording bar's Stop control before the
        # first stop has finished. `_stop_recording()` itself checks this
        # before calling `backend.stop()`, so a request that lands mid-stop
        # through either entry point is a no-op rather than a second stop
        # or a new snip.
        self._stopping_recording = False
        # True only while a backend's blocking start() is in flight on a
        # worker thread. The UI is live during that -- which is the whole
        # point -- so anything reachable in half a second has to know
        # there is a recording that has been asked for but does not yet
        # exist, and `_pending_start_request` carries what the user asked
        # for meanwhile. See `_start_recorder_responsively`.
        self._starting_recording = False
        self._pending_start_request: str | None = None
        self._recording_started_at: float | None = None
        # Whether the active recording is currently paused, the wall-clock
        # moment the current pause began (None while not paused), and how
        # much wall-clock time earlier pauses in this same recording have
        # already spent -- `_elapsed_text()` subtracts both so the readout,
        # and the finished summary built from it, report recorded length
        # rather than wall clock, across as many pause/resume cycles as the
        # user makes.
        self._recording_paused = False
        self._recording_paused_at: float | None = None
        self._recording_paused_total = 0.0
        # No QObject parent -- same reasoning as `_recording_delay_timer`
        # above: this attribute's own strong reference is what keeps it
        # alive.
        self._recording_elapsed_timer: QTimer | None = None
        # The pill widget, or None when there was no room for one (or no
        # recording is active) -- see `_place_recording_hud`.
        self._recording_hud: RecordingBar | None = None
        # The countdown numeral goes *inside* the recorded region rather
        # than on the bar -- see `CountdownNumeral`. Held separately
        # because it is torn down a stage earlier than the bar is.
        self._countdown_numeral: CountdownNumeral | None = None
        # Where the bar's centre stays while its width changes with state.
        self._recording_bar_anchor = None
        # True only when a whole-monitor recording's Hyprland bar was
        # successfully placed on a different, therefore unrecorded, output.
        self._recording_hud_clear_of_full_screen = False
        # The open dropdown, held so Python does not collect a parentless
        # popup out from under the user mid-choice.
        self._flow_menu: FlowMenu | None = None
        # The update check in flight, if any -- see check_for_updates.
        self._update_check: updates.UpdateCheck | None = None
        # What the last check found once it found something newer, and
        # the download of it while one is running.
        self._available_update: updates.Release | None = None
        self._update_download: updates.Download | None = None
        # One guard for all three bar menus: it blocks only the control
        # the pointer is over, so clicking Audio while Delay is open
        # still swaps them in one press. See MenuReopenGuard.
        self._flow_menu_guard = MenuReopenGuard()
        # Remembered, across recordings and restarts: see
        # `setup_desktop.load_recording_audio`.
        self._recording_audio = setup_desktop.load_recording_audio()
        # The file the finished bar is currently describing, so Discard has
        # something to remove once there is no recording left to stop.
        self._landed_recording: Path | None = None
        self._done_timer: QTimer | None = None
        # The bar and geometry last handed to the compositor -- see
        # `_reposition_recording_bar`.
        self._recording_bar_placed: tuple | None = None
        # The in-flight "gif" landing's converter -- held explicitly, the
        # same as `player.py`'s own `self._exporter`, because a Qt parent
        # keeps the C++ side alive but not the Python wrapper carrying this
        # method's signal connections. See `_land_recording_as_gif`.
        # More than one, because nothing stops a second recording while the
        # first is still being converted.
        self._gif_landings: list[_GifLanding] = []
        # Set while what is being recorded must be saved and nothing else:
        # the app is leaving, and a clipboard, a player or a conversion
        # would not outlive it.
        self._save_before_quitting = False
        self._watching_for_termination = False
        # The red outline around what is being recorded. The overlay is
        # gone by then and took the frame with it, so without this there is
        # nothing on screen saying which region is live.
        self._region_frame = RegionFrame()

        self._overlay: OverlayWindow | None = None
        # How long the last snip took to open -- see `_note_slow_snip`.
        self.last_snip_timing_ms: dict[str, float] = {}
        # Held for the same reason `_overlay` is: a parentless widget is
        # fair game for the GC while its window is still on screen.
        self._settings: SettingsDialog | None = None
        # The combination the OS has now, as far as this process knows: what
        # a Save in Settings is compared with. None when nothing has been
        # seen to take.
        self._bound_shortcut: str | None = None
        self._bind_failed = False
        self._history_panel: history.HistoryPanel | None = None
        self._editor: EditorWindow | None = None
        self._pins: list[PinWindow] = []
        # Set by install_hotkey_listener(), not here -- see its own
        # docstring for why registering the real Windows hotkey is kept out
        # of __init__.
        self.hotkey_filter: HotkeyEventFilter | None = None

        # Stock Ubuntu GNOME shows no legacy tray icon at all without the
        # AppIndicator extension: calling show() unconditionally left the
        # app resident -- holding the single-instance claim -- with no
        # icon, no menu, and no way to quit it except pkill (SNX-54). The
        # tray icon and menu are still built either way (showMessage() on
        # the icon is still a usable, if invisible, notification sink, and
        # the menu costs nothing unshown), but show() itself is gated on
        # this check.
        self._tray_available = QSystemTrayIcon.isSystemTrayAvailable()
        # The other half: Settings can turn the icon off on a desktop that
        # would show one. `_tray_shown` is the question anything putting a
        # message somewhere has to ask.
        self._tray_wanted = setup_desktop.load_tray_toggles()["tray"]

        # A downloaded update that came while a recording was running, and
        # what looks for the moment it can be installed.
        self._waiting_update: Path | None = None
        self._update_timer = QTimer()
        self._update_timer.setInterval(self._UPDATE_WAIT_MS)
        self._update_timer.timeout.connect(self._install_waiting_update)
        self._balloon_timer = QTimer()
        self._balloon_timer.setSingleShot(True)
        self._balloon_timer.setInterval(self._BALLOON_MS)
        self._balloon_timer.timeout.connect(self._show_or_hide_tray_icon)

        # The window icon is set here, not left to whatever an individual
        # window (the overlay, later a dialog) might set for itself, so
        # every window this process ever shows -- and the window
        # switcher/taskbar entry for it -- carries the real icon rather
        # than Qt's default, from the moment the app has a QApplication at
        # all.
        icon = load_app_icon()
        QApplication.instance().setWindowIcon(icon)

        # Built once, not reconstructed per-recording -- `_start_recording_ui`/
        # `_teardown_recording_ui` just swap `self._tray_icon`'s icon between
        # these two (SNX-123 ticket 8).
        self._idle_tray_icon = icon
        self._recording_tray_icon = _build_recording_tray_icon(icon)

        self._tray_icon = QSystemTrayIcon(icon)
        menu = QMenu()
        self._tray_menu = menu
        # A single Snip item, not one per capture mode: OverlayWindow's own
        # capture-mode popover (CaptureModePopover, opened from its floating
        # bar's chip) is what picks Region/Window/Full screen/Browser now,
        # so the tray no longer needs a separate entry point for each -- the
        # old per-mode menu existed only because the previous Overlay/Editor
        # pair couldn't change mode once a selection was already open.
        self.snip_action = menu.addAction("Snip")
        self.snip_action.triggered.connect(self.start_capture)
        # The history panel is also a click on the icon, but GNOME's
        # indicator passes no clicks on, so it needs a menu row as well.
        self.history_action = menu.addAction("Show history")
        self.history_action.triggered.connect(self.open_history)
        # #85: the Recent section. A submenu, not a batch of top-level rows,
        # so an empty list costs the top-level menu nothing at all --
        # `_rebuild_recent_menu` inserts and removes its one menu action
        # rather than leaving it in place disabled, which is the "greyed
        # placeholder" the ticket rules out.
        self._recent_menu = QMenu("Recent saves")
        # The last few things snipux copied, to copy again. Shown and hidden
        # the same way Recent is; output.py holds the list, in memory only.
        self._copy_history_menu = QMenu("Recent copies")
        # The editor, reachable without taking a snip or recording first --
        # for something taken earlier, or by another tool.
        self.editor_action = menu.addAction("Open editor")
        self.editor_action.triggered.connect(lambda checked=False: self.open_editor())
        menu.addSeparator()
        self.settings_action = menu.addAction("Settings...")
        self.settings_action.triggered.connect(self.open_settings)
        # Disabled by default and only ever enabled while a recording is
        # actually active -- `RecordingBar`'s own docstring is deliberate
        # that its pill is one click target, so a second, distinct way to
        # end a recording (discard, not stop-and-land) lives here instead
        # (recording.md ticket 9). Flipped in the same two places
        # `_start_recording_ui`/`_teardown_recording_ui` already flip the
        # tray icon.
        self.discard_action = menu.addAction("Discard recording")
        self.discard_action.triggered.connect(self._discard_recording)
        self.discard_action.setEnabled(False)
        # Asks now. Snipux also looks once a day by itself (see updates.py),
        # and all either can do is change this item's text: installing is
        # only ever a click.
        self.update_action = menu.addAction("Check for updates")
        self.update_action.triggered.connect(self._on_update_action)
        self.report_action = menu.addAction("Report a problem...")
        self.report_action.triggered.connect(self.report_problem)
        self.quit_action = menu.addAction("Quit")
        self.quit_action.triggered.connect(self._quit)
        # #85: rebuilds on `aboutToShow`, but that alone is not trusted --
        # whether GNOME's AppIndicator extension actually asks for the menu
        # over D-Bus before opening it (which is what would fire this) has
        # not been confirmed, so a capture landing is the rebuild
        # `_on_captured`/`_land_recording` can each count on for real.
        menu.aboutToShow.connect(self._rebuild_recent_menu)
        # A copy can come from the overlay, a review window or a pin, none
        # of which go through this controller, so output.py tells us
        # instead of the menu relying on `aboutToShow` alone.
        output.set_copy_history_listener(self._rebuild_copy_history_menu)
        self._tray_icon.setContextMenu(menu)
        # A click on the icon itself opens Settings. Nothing listened to
        # the icon before, so clicking it did nothing at all -- and the
        # menu's own Settings item is a right-click plus a click away.
        self._tray_icon.activated.connect(self._on_tray_activated)
        # Rows only. Their pictures mean decoding every recent save -- about
        # 70 ms for each 4K PNG -- and that was paid here, before the tray
        # icon was on screen. `warm_recent_thumbnails` adds them afterwards.
        self._rebuild_recent_menu(thumbnails=False)
        self._rebuild_copy_history_menu()

        if self._tray_available:
            self._show_or_hide_tray_icon()
        else:
            # Told once, on stdout, rather than left to be discovered by
            # `ps`/pkill: the keybinding (--snip) is still the way in with
            # no tray, but quitting needs a real answer now that there's no
            # Quit menu item visible to click.
            log.note(
                "No system tray detected -- Snipux will run without a tray "
                "icon or menu. It is still listening for snip requests "
                "(e.g. via `snipux --snip`, typically bound to a key); to "
                "quit it, run `snipux --quit`."
            )
            # Not the last word. Started at login, Snipux is up seconds
            # before the panel that hosts tray icons is, and asking only
            # once left it without an icon, a menu or a single notification
            # for the rest of the session -- every "Copied" and "Saved to"
            # went to a log nobody reads. So it keeps asking.
            self._tray_watch = QTimer(self._tray_icon)
            self._tray_watch.setInterval(self._TRAY_WATCH_MS)
            self._tray_watch.timeout.connect(self._look_for_the_tray)
            self._tray_watch.start()

        self._listen()

    def _listen(self) -> None:
        self._transport.listen(
            self.start_capture,
            self.open_settings,
            self.open_path,
            self.open_editor,
            self.open_history,
            self._quit,
        )

    def _rebuild_recent_menu(self, *, thumbnails: bool = True) -> None:
        """Refresh the tray's Recent section from what is actually still on
        disk (#85).

        Called when a capture lands (`_on_captured`, `_land_recording`) and
        from the tray menu's own `aboutToShow` -- see the `aboutToShow`
        connection above for why a capture landing has to trigger this too,
        not just the signal.

        An entry whose file has been moved, renamed or deleted since it was
        written is dropped here, and the stored list is rewritten to just
        the survivors -- so a file that vanished once does not keep costing
        every later rebuild, and a hand-emptied folder simply empties the
        section. The config file is only actually rewritten when something
        was dropped -- an untouched list (the common case: nothing landed
        since the last rebuild) leaves it alone rather than restamping it
        on every menu popup for no reason.

        The section itself is a submenu (`self._recent_menu`), inserted
        before Settings only while it has rows and removed outright when it
        doesn't -- nothing greyed out, nothing shown for an empty list.

        `thumbnails` is False for the one build made while starting up --
        see `warm_recent_thumbnails`.
        """
        stored = setup_desktop.load_recent_captures()
        survivors = [path for path in stored if path.exists()]
        if survivors != stored:
            setup_desktop.save_recent_captures(survivors)
        if not setup_desktop.load_tray_toggles()["recent"]:
            # Off in Settings. The list itself is kept: the history panel and
            # the editor show it too.
            survivors = []

        self._recent_menu.clear()
        for path in survivors:
            action = self._recent_menu.addAction(path.name)
            thumbnail = history.saved_thumbnail(path) if thumbnails else None
            if thumbnail is not None:
                action.setIcon(self._menu_thumbnail(thumbnail))
            action.triggered.connect(lambda checked=False, p=path: self._open_recent_capture(p))

        menu_action = self._recent_menu.menuAction()
        if survivors:
            if menu_action not in self._tray_menu.actions():
                # Right above Copy history when that is showing, so the two
                # lists of past things sit together under Snip.
                history_action = self._copy_history_menu.menuAction()
                if history_action in self._tray_menu.actions():
                    before = history_action
                else:
                    before = self.editor_action
                self._tray_menu.insertMenu(before, self._recent_menu)
        elif menu_action in self._tray_menu.actions():
            self._tray_menu.removeAction(menu_action)
        if self._editor is not None:
            self._editor.refresh_recent()

    def warm_recent_thumbnails(self) -> None:
        """Make the Recent rows' pictures off the UI thread, then put them
        on the rows. Called once by the process that becomes resident, after
        the tray icon is up. The rebuild that follows is not left to the
        menu's `aboutToShow`, which GNOME's indicator may never send."""
        warmup = history.ThumbnailWarmup(self._existing_recent_captures())
        warmup.finished.connect(self._rebuild_recent_menu)
        # Held: the signal is delivered through this object.
        self._thumbnail_warmup = warmup
        warmup.start()

    _COPY_HISTORY_LABEL_CHARS = 40
    _COPY_HISTORY_THUMBNAIL = 48

    def _rebuild_copy_history_menu(self) -> None:
        """Refresh the tray's Copy history section: newest first, a click
        copies that entry again. Shown only while it has rows, the same
        as Recent, and placed just below it."""
        items = self._live_copy_history()
        self._copy_history_menu.clear()
        for item in items:
            action = self._copy_history_menu.addAction(self._copy_history_label(item))
            if item.kind == "image":
                action.setIcon(self._menu_thumbnail(item.value))
            action.triggered.connect(lambda checked=False, i=item: self._recopy(i))
        if items:
            self._copy_history_menu.addSeparator()
            clear = self._copy_history_menu.addAction("Clear history")
            clear.triggered.connect(output.clear_copy_history)

        menu_action = self._copy_history_menu.menuAction()
        if items:
            if menu_action not in self._tray_menu.actions():
                self._tray_menu.insertMenu(self.editor_action, self._copy_history_menu)
        elif menu_action in self._tray_menu.actions():
            self._tray_menu.removeAction(menu_action)
        self._refresh_history_panel()

    def _menu_thumbnail(self, image: QImage) -> QIcon:
        return QIcon(QPixmap.fromImage(image.scaled(
            self._COPY_HISTORY_THUMBNAIL,
            self._COPY_HISTORY_THUMBNAIL,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )))

    def open_history(self) -> None:
        """Show the history panel, or bring back the one already open."""
        if self._history_panel is not None and self._history_panel.isVisible():
            self._history_panel.raise_()
            self._history_panel.activateWindow()
            return
        panel = history.HistoryPanel(self._live_copy_history(), self._existing_recent_captures())
        panel.copy_requested.connect(self._on_history_copy)
        panel.open_requested.connect(self._on_history_open)
        panel.destroyed.connect(self._forget_history_panel)
        self._history_panel = panel
        panel.show_beside_tray()
        platform.current.take_keyboard_focus(panel)

    def _forget_history_panel(self) -> None:
        if self._history_panel is not None and self._history_panel.is_gone():
            self._history_panel = None

    def _existing_recent_captures(self) -> list[Path]:
        return [path for path in setup_desktop.load_recent_captures() if path.exists()]

    def _live_copy_history(self) -> list:
        """What was copied and can be copied again: a copied recording is a
        reference to a file, and there is nothing to list once it is gone."""
        return [
            item for item in output.copy_history()
            if item.kind != "file" or item.value.exists()
        ]

    def _refresh_history_panel(self) -> None:
        panel = getattr(self, "_history_panel", None)
        if panel is not None:
            panel.refresh(self._live_copy_history(), self._existing_recent_captures())

    def _on_history_copy(self, entry) -> None:
        """A click in the panel: a copy goes back on the clipboard as it
        was; a saved file goes on as its picture, or as the file itself for
        a recording -- the same two shapes a fresh one would have had."""
        if isinstance(entry, Path):
            if not self._still_there(entry):
                self._rebuild_recent_menu()
                self._refresh_history_panel()
                return
            image = QImage()
            if entry.suffix.lower() not in history.VIDEO_SUFFIXES:
                image = QImageReader(str(entry)).read()
            if image.isNull():
                output.copy_file_to_clipboard(entry)
            else:
                output.copy_image_to_clipboard(image)
        else:
            if entry.kind == "file" and not self._still_there(entry.value):
                self._refresh_history_panel()
                return
            output.recopy(entry)
        if self._history_panel is not None:
            self._history_panel.close()
        self._report_shortcut("Copied to clipboard")

    def _on_history_open(self, path: Path) -> None:
        if self._history_panel is not None:
            self._history_panel.close()
        self._open_recent_capture(path)

    def _copy_history_label(self, item) -> str:
        when = item.copied_at.strftime("%H:%M")
        if item.kind == "image":
            return f"Picture {item.value.width()}×{item.value.height()}  ·  {when}"
        if item.kind == "file":
            return f"{item.value.name}  ·  {when}"
        # The first line only, and not all of that: a menu row is not the
        # place to read a paragraph of recognised text.
        text = " ".join(item.value.split())
        if len(text) > self._COPY_HISTORY_LABEL_CHARS:
            text = text[: self._COPY_HISTORY_LABEL_CHARS - 1] + "…"
        return f"“{text}”  ·  {when}"

    def _still_there(self, path: Path) -> bool:
        """Whether `path` can be copied, saying so when it cannot. Copying a
        file puts a reference to it on the clipboard, so a missing one would
        copy without complaint and paste nothing."""
        if path.exists():
            return True
        self._report_shortcut(f"{path.name} is gone -- it was moved, renamed or deleted.")
        return False

    def _recopy(self, item) -> None:
        if item.kind == "file" and not self._still_there(item.value):
            return
        output.recopy(item)
        self._report_shortcut("Copied to clipboard")

    def _open_recent_capture(self, path: Path) -> None:
        """Open a Recent-section row in the system's default app for it
        (#85) -- never snipux's own review window or player, which are for
        something just captured, not something being revisited later.

        `_rebuild_recent_menu` only runs when a capture lands or the tray
        menu is about to show, so a file can still vanish in the gap
        between that rebuild and an actual click. Caught here rather than
        left to `QDesktopServices.openUrl` fail silently: the entry is
        dropped from the stored list so the next rebuild does not have to
        rediscover it is gone, and a toast says why nothing opened.
        """
        if not path.exists():
            survivors = [p for p in setup_desktop.load_recent_captures() if p != path]
            setup_desktop.save_recent_captures(survivors)
            self._rebuild_recent_menu()
            self._report_shortcut(f"{path.name} is gone -- it was moved, renamed or deleted.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # GNOME's indicator sends no clicks at all and only opens the menu,
    # which is why Settings and Show history are both menu rows too.
    # `MiddleClick` is deliberately ignored: it pastes on X11, and a paste
    # gesture that opened a window would be a surprise.
    def _on_tray_activated(self, reason) -> None:
        """One click opens the history panel, two open Settings.

        Windows reports a double click as `Trigger` then `DoubleClick`, so
        the panel waits out the double-click interval first: opened at
        once, it would appear under every Settings window too."""
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._single_click_timer().stop()
            self.open_settings()
        elif reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._single_click_timer().start(
                QGuiApplication.styleHints().mouseDoubleClickInterval()
            )

    def _single_click_timer(self) -> QTimer:
        timer = getattr(self, "_single_click", None)
        if timer is None:
            timer = QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(lambda: self.open_history())
            self._single_click = timer
        return timer

    def open_settings(self) -> None:
        """Show the Settings window, or raise the one already open.

        Held on `self` for the same reason `_overlay` is: a parentless
        widget is fair game for Python's GC to collect out from under a
        window still on screen. Non-modal, so a snip can still be taken
        while it is open.
        """
        if self._settings is None or not self._settings.isVisible():
            if HotkeyEventFilter.is_available():
                self._bound_shortcut = getattr(platform.current, "registered_shortcut", None)
            elif not self._bind_failed:
                self._bound_shortcut = setup_desktop.load_shortcut()
            self._settings = SettingsDialog(
                on_saved=self._on_settings_saved, on_report_problem=self.report_problem
            )
        _present(self._settings)

    def report_problem(self) -> None:
        report.open_report(crash_log_path(), log.notes_path())

    def _on_settings_saved(self) -> None:
        """Apply what Settings just wrote.

        The shortcut has to be re-bound, not merely remembered -- the
        stored value is what survives the next `--setup` (Linux) or process
        restart (Windows), but neither GNOME nor a still-running
        `RegisterHotKey` registration knows about a change to it on their
        own. The platform seam chooses Windows' live `RegisterHotKey`, GNOME's
        custom keybinding, or Hyprland's config binding. Bypassing it on Linux
        made Settings try GNOME even in a Hyprland session.

        Only when it changed, or when the last try did not take. Binding on
        every Save put back a shortcut the user had since changed in GNOME's
        own settings, and announced a shortcut nobody had touched.
        """
        self._tray_wanted = setup_desktop.load_tray_toggles()["tray"]
        if self._tray_available:
            self._show_or_hide_tray_icon()
        self._rebuild_recent_menu()

        shortcut = setup_desktop.load_shortcut()
        if shortcut == self._bound_shortcut:
            return
        message = platform.current.bind_shortcut()
        # Linux's report is all there is to go by: the shortcut belongs to
        # the desktop, which says nothing back.
        self._bind_failed = not message.startswith("Bound")
        self._bound_shortcut = None if self._bind_failed else shortcut
        self._report_shortcut(message)

    # How often to look for a tray that was not there at startup. A panel
    # can also be restarted at any time, so this never gives up; the check
    # is one cached answer from Qt.
    _TRAY_WATCH_MS = 3000

    # How long an icon that is turned off stays up for one balloon.
    _BALLOON_MS = 8000

    def _look_for_the_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self._tray_watch.stop()
        self._tray_available = True
        self._show_or_hide_tray_icon()

    @property
    def _tray_shown(self) -> bool:
        return self._tray_available and self._tray_wanted

    def _show_or_hide_tray_icon(self) -> None:
        if self._tray_shown:
            self._tray_icon.show()
        else:
            self._tray_icon.hide()

    def _report_shortcut(self, message: str) -> None:
        """Tell the user how something they asked for went."""
        self._notify(message)

    def _notify(self, message: str, *, title: str = "Snipux", warning: bool = False) -> None:
        """Say `message` outside any window: the tray's balloon, or a
        desktop notification of our own where there is no icon to hang one
        from (SNX-54).

        What a warning says is kept in the log as well whenever there is no
        icon, and so is anything the desktop has no other way to show.
        """
        if self._tray_shown:
            icon = QSystemTrayIcon.MessageIcon
            self._tray_icon.showMessage(
                title, message, icon.Warning if warning else icon.Information
            )
            return
        line = message if title == "Snipux" else f"{title}: {message}"
        notified = platform.current.notify(title, message)
        if not notified and self._tray_available:
            # Windows, with the icon turned off: a balloon can only hang
            # from an icon, so it is put up for as long as the balloon is.
            self._tray_icon.show()
            self._tray_icon.showMessage(title, message)
            self._balloon_timer.start()
            notified = True
        if warning or not notified:
            log.note(line)
        else:
            print(line)

    def install_hotkey_listener(self) -> None:
        """Register the Windows global capture hotkey (defaulting to
        Ctrl+Alt+S) and start listening for it (SNX-91). A no-op everywhere
        else -- GNOME already owns the keybinding on Linux and invokes
        `snipux --snip` itself, so there is nothing here for this process to
        listen for.

        Called once by `app.py`'s `_become_resident()`, for the process
        that is actually going to stay resident -- not from `__init__`,
        which every test in test_app.py constructs directly. `RegisterHotKey`
        is a real OS-level registration for as long as this call holds it
        (the whole point, per CLAUDE.md and the ticket: the resident process
        owns the key while it runs), so it belongs to the one process that
        is really going to run, not to every `AppController` a test happens
        to build.

        A clash with another application's own hotkey -- the one failure
        mode `RegisterHotKey` documents -- is reported by name rather than
        swallowed; `platform.current.registered_shortcut` staying `None`
        afterwards is how that is told apart from success without parsing
        the report string (see `WindowsPlatform.bind_shortcut`).
        """
        if not HotkeyEventFilter.is_available():
            return

        self.hotkey_filter = HotkeyEventFilter(self.start_capture)
        QApplication.instance().installNativeEventFilter(self.hotkey_filter)
        # Best-effort: Windows already releases the registration itself the
        # moment this process's thread goes away, clean exit or not (see
        # WindowsPlatform.unbind_shortcut), so this is tidiness for a clean
        # Quit, not the mechanism a restart's re-registration depends on.
        QApplication.instance().aboutToQuit.connect(platform.current.unbind_shortcut)

        message = platform.current.bind_shortcut()
        platform.current.shortcut_problem = None
        if platform.current.registered_shortcut is None:
            platform.current.shortcut_problem = message
            self._report_shortcut(message)

    def recover_leftover_takes(self) -> None:
        """Move recordings a previous run never saved to where they can be
        found, and say so.

        From `_become_resident()` and not `__init__`, for the reason
        `install_hotkey_listener` gives -- and because the tray that says
        where they went has to exist by then.
        """
        leftovers, self._leftover_takes = self._leftover_takes, []
        if not leftovers:
            return
        self._take_recovery = _TakeRecovery(leftovers)
        # Queued: emitted from the worker, delivered here.
        self._take_recovery.done.connect(
            self._on_takes_recovered, Qt.ConnectionType.QueuedConnection
        )
        self._take_recovery.start()

    def _on_takes_recovered(self, recovered: list) -> None:
        self._take_recovery = None
        if not recovered:
            return
        if len(recovered) == 1:
            self._report_shortcut(
                "Snipux closed before a recording was saved. What there is of "
                f"it is at {recovered[0]}"
            )
            return
        self._report_shortcut(
            f"Snipux closed before recordings were saved. {len(recovered)} files "
            f"are in {recovered[0].parent}"
        )

    def run_first_launch_setup(self) -> None:
        """Install desktop integration once, the first time this process is
        ever the resident instance (SNX-95) -- so `snipux --setup` is not a
        step anyone has to remember to run before the app is actually
        usable.

        `setup_desktop.load_setup_complete()` is the record that it ran at
        all, and `load_integration_target()` is the record of *which build
        it ran for*. The second exists because the first is not enough:
        install the Windows installer over a pip install, or the .deb over
        a pipx one, and setup has certainly run -- for a binary that is
        still sitting on disk and is no longer the one you just installed.
        The Start Menu entry and the autostart entry both keep launching
        the old one, which is how an upgrade silently un-upgrades itself at
        the next login. Measured on a real machine doing exactly that.

        So a launch whose own path is not the one the entries name rewrites
        them, quietly, and says nothing: the user did not ask for a report,
        they asked for the version they installed. `--setup` stays the
        explicit way to redo it by hand, and `--remove` deletes the config
        file both records live in, so a later launch sets up from scratch
        rather than assuming the install is still there.

        Called once by `_become_resident()`, the same place
        `install_hotkey_listener()` is and for the same reason: this is the
        process that is actually going to stay resident, not every
        `AppController` a test happens to construct directly.

        A platform with nothing behind the seam yet (macOS today) must not
        stop the app from starting just because it can't set itself up --
        `UnimplementedPlatformError` is caught and reported through
        `_report_shortcut` the same way any other step that can't run is,
        the "a failure must not stop the rest" rule CLAUDE.md states for
        capture backends, applied one level up here. Every other failure --
        no graphical session, no permission to write a shortcut -- is
        already a step-level note `install_desktop_integration()` itself
        prints and recovers from (see `setup_desktop.run_setup()`), so
        there is nothing left for this method to catch.
        """
        if setup_desktop.load_setup_complete():
            self._repoint_integration_if_stale()
            return

        try:
            done = platform.current.install_desktop_integration() == 0
        except platform.UnimplementedPlatformError as exc:
            # Recorded anyway: retrying (and re-printing this note) on
            # every single launch would be worse than a user re-running
            # --setup once real support lands on this platform.
            setup_desktop.save_setup_complete(True)
            self._report_shortcut(str(exc))
            return

        if not done:
            # Nothing was written, so nothing is announced and no target is
            # recorded: a launch that does find one sets up then. Recorded as
            # having run, or this would be said at every launch from a
            # checkout.
            setup_desktop.save_setup_complete(True)
            self._report_shortcut(
                "Snipux could not add itself to the app menu or to what starts "
                "at login. Run `snipux --setup` to see why."
            )
            return

        setup_desktop.save_setup_complete(True)
        setup_desktop.save_integration_target(self._integration_target())
        setup_desktop.save_integration_revision(setup_desktop.INTEGRATION_REVISION)
        problem = platform.current.shortcut_problem
        if problem is not None:
            # Announcing a shortcut that was never bound sent people looking
            # for what was wrong with their keyboard.
            self._report_shortcut(
                f"Snipux is set up and starts at login, but its shortcut is not: {problem}"
            )
            return
        shortcut = setup_desktop.human_shortcut(setup_desktop.load_shortcut())
        self._report_shortcut(
            f"Snipux is set up: it starts at login, and {shortcut} starts a "
            "snip. Change the shortcut any time in Settings."
        )

    @staticmethod
    def _integration_target() -> str:
        """The path the desktop entries would be written with right now.

        `find_console_script()` and not `sys.executable`, because it already
        answers this question per build: the AppImage file rather than the
        squashfs mount it is running from, the frozen exe rather than an
        interpreter, and pip's own console script rather than python.exe --
        which is what makes this comparable across launches of the *same*
        install while still differing between two different ones.
        """
        found = setup_desktop.find_console_script()
        return str(found) if found is not None else ""

    def _repoint_integration_if_stale(self) -> None:
        """Rewrite the desktop entries when they name a different build, or
        were written by a snipux that wrote fewer of them.

        Silent on the happy path, which is nearly every launch: the record
        matches and there is nothing to do. An empty record is the same
        answer -- it means the entries predate this record existing, and
        rewriting them to the build that is running is right either way.
        An older `INTEGRATION_REVISION` with the same build is an upgrade
        from a snipux without the editors: it gets just their entries,
        without the user running --setup again.
        """
        target = self._integration_target()
        if not target:
            return
        moved = target != setup_desktop.load_integration_target()
        behind = setup_desktop.load_integration_revision() < setup_desktop.INTEGRATION_REVISION
        if not moved and not behind:
            return
        try:
            if moved:
                # Windows bound it before this, and has said so already.
                already_said = platform.current.shortcut_problem
                if platform.current.install_desktop_integration() != 0:
                    # Not recorded, so the next launch tries again.
                    return
                problem = platform.current.shortcut_problem
                if problem is not None and problem != already_said:
                    # The one thing here worth saying: the old binding names
                    # a build that may be gone.
                    self._report_shortcut(
                        f"The shortcut could not be pointed at this Snipux: {problem}"
                    )
            else:
                # Only what is new. Rerunning all of it would put back a
                # shortcut rebound in GNOME's own settings, or an autostart
                # entry the user deleted.
                if platform.current.install_editor_integration() != 0:
                    # Not recorded, so the next launch tries again.
                    return
        except platform.UnimplementedPlatformError:
            # Nothing to re-point on a platform that never pointed anywhere.
            return
        setup_desktop.save_integration_target(target)
        setup_desktop.save_integration_revision(setup_desktop.INTEGRATION_REVISION)

    def _quit(self) -> None:
        # Here and not only in `aboutToQuit`, while there is still an event
        # loop to keep the screen alive and a tray to say where it went.
        self._save_running_recording()
        # Closes every window first, so one with work to lose can refuse.
        QApplication.instance().quit()

    def _finish_recording_work(self) -> None:
        """`aboutToQuit`: leave nothing half-done. Quitting is settled by
        now, however it came about -- a session ending goes through neither
        `_quit` nor any window's close.

        A recording being converted to a GIF is saved as the video it is,
        and an export still running is stopped: the recording it is of is
        already safe.
        """
        self._save_running_recording()
        for landing in list(self._gif_landings):
            landing.exporter.cancel()
            self._land_instead_of_gif(landing, "Snipux closed before the GIF was made.")
        for player in self._players:
            player.cancel_export()

    def _save_running_recording(self) -> None:
        """Stop and save whatever is being recorded, because snipux is about
        to go. Safe to call twice.

        Not asked about: there is one sensible answer, and the process may
        be gone before a question could be. Quitting used to leave the only
        copy for the next launch to delete, and the recorder itself running
        with nothing to stop it.
        """
        if self._starting_recording:
            # There is nothing to stop yet. Quitting ends the wait for it,
            # and `_start_armed_recording` acts on this.
            if self._pending_start_request != "discard":
                self._pending_start_request = "quit"
        elif self._stopping_recording:
            self._save_before_quitting = True
        elif self._active_recording is not None:
            self._save_before_quitting = True
            self._stop_recording()

    def _watch_for_termination(self) -> None:
        """Save the recording when the session ends by asking the process to
        go, which is how a Linux logout ends one.

        Only while recording, and never over a handler somebody else set:
        Python runs one between its own instructions, and an idle snipux
        executes none for minutes -- it would have stopped being possible to
        `kill` it at all. A recording ticks every second.
        """
        try:
            if signal.getsignal(signal.SIGTERM) is signal.SIG_DFL:
                # Not from in here, which may be inside any Qt call.
                signal.signal(
                    signal.SIGTERM, lambda *_: QTimer.singleShot(0, self._quit)
                )
                self._watching_for_termination = True
        except ValueError:
            # Not the main thread.
            pass

    def _stop_watching_for_termination(self) -> None:
        if self._watching_for_termination:
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            self._watching_for_termination = False

    def _busy_with_a_recording(self) -> str | None:
        """Why snipux cannot be replaced by a new version just now."""
        if (
            self._starting_recording
            or self._stopping_recording
            or self._active_recording is not None
        ):
            return "A recording is running."
        if self._gif_landings or any(player.is_exporting for player in self._players):
            return "A recording is still being exported."
        return None

    def _real_monitor_geometries(self) -> list[QRectF]:
        return [QRectF(screen.geometry()) for screen in QGuiApplication.screens()]

    def start_capture(self) -> None:
        # SNX-123 ticket 8: the capture hotkey (and every other caller of
        # this single funnel -- the tray's own Snip action, --snip's
        # transport listener, a forwarded request from a second launch)
        # doubles as the stop control while a recording is running, ahead
        # of the overlay-open guard below (which is moot here anyway --
        # `_active_recording` is only ever set after `_commit_selection`'s
        # record branch has already closed the overlay). `_active_recording`
        # stays set for the whole duration of a `_stop_recording()` call
        # (see its own docstring), so a request that lands while one is
        # still unwinding sails past this check too -- `_stop_recording()`
        # itself is what turns that into a no-op rather than a second stop,
        # so every entry point (this one, and the HUD's own click handler)
        # gets the guard for free instead of each re-checking it here.
        if self._active_recording is not None:
            self._stop_recording()
            return

        # A recording that has been asked for but has not started yet. The
        # shortcut means "stop" for a running recording, and it means the
        # same here -- the alternative is opening a fresh overlay over a
        # recording that is about to begin filming it.
        if self._starting_recording:
            self._pending_start_request = "stop"
            return

        # An armed or counting-down recording is abandoned, and a fresh
        # snip opens -- this does not fall through to a `return`.
        #
        # It used to *start* the recording, on the reasoning that the
        # hotkey and the bar should always do the same thing. That was
        # wrong about which thing. This shortcut means "give me a new
        # snip" everywhere else in the app, and a user who has drawn the
        # wrong region reaches for it precisely to draw another one:
        # "i tried to cancel and redraw where i wanted to record and i went
        # to reopen the snipux so i can draw a new region and it just
        # started recording". Starting is the Record button's job, and
        # Enter's.
        if self._countdown_timer is not None or self._armed_recording is not None:
            self._cancel_armed_recording()

        # The summary of the last recording is a notification, and this is
        # the next thing the user asked for. Left up it is photographed
        # into the frozen frame and then sits on top of it as well.
        if self._done_timer is not None:
            self._close_recording_bar()
            QApplication.processEvents(
                QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            )

        # No mode parameter: an OverlayWindow starts in Region and lets its
        # own capture-mode popover switch to Window/Full screen/Browser, so
        # every caller here -- the tray's own Snip action, the --snip
        # transport listener wired below, and a forwarded request from a
        # second launch -- needs no mode of its own to pass in.
        #
        # SNX-62: this used to read `self._overlay.isVisible()` instead of
        # just `is not None` -- but Copy and Save (before this ticket)
        # flattened the image and toasted without ever dismissing the
        # overlay, so `isVisible()` stayed True forever after either one and
        # every later snip request was silently refused for the rest of the
        # session. `_on_overlay_dismissed` below is now the single place
        # `self._overlay` is cleared, driven by `OverlayWindow`'s own
        # `on_dismissed` hook -- which fires exactly once, from
        # `closeEvent`, for every way a session actually ends (Copy, Save,
        # Enter, Esc) -- so this guard no longer depends on a widget
        # property that a future dismissal path could leave stale again.
        if self._overlay is not None:
            # A Snip request arrived while an overlay is genuinely still
            # open -- a tray double-click, or a second shortcut press while
            # already selecting. Opening a second overlay on top of the
            # first would be wrong, but so was the silent no-op this used to
            # be: an overlay the user has lost track of (they looked away,
            # or clicked onto another screen) turns every later press of the
            # shortcut into nothing at all, with no clue why. That is
            # indistinguishable from the keybinding having stopped working,
            # and was reported as exactly that.
            #
            # Showing the overlay they already have is both the honest
            # answer and the actionable one -- it is right there, and Esc
            # closes it. `_reveal` covers the case where the request landed
            # inside the window's own opacity-0 reveal delay, which would
            # otherwise raise something still invisible.
            if self._overlay.isVisible() or self._overlay.counting_down:
                self._overlay._reveal()
                self._overlay.raise_()
                self._overlay.activateWindow()
                return
            # Hidden and not waiting out a delay: whatever was meant to show
            # it again failed. There is nothing to bring back, and returning
            # here turned every later press into nothing at all, so it is
            # dropped and this press snips afresh.
            stale, self._overlay = self._overlay, None
            stale.close()

        # While the screenshot is being taken, ask the desktop the things the
        # overlay will want to know the moment it has the picture.
        threading.Thread(
            target=platform.current.prefetch_snip_state,
            args=(
                [screen.name() for screen in QGuiApplication.screens()],
                self._geometry_provider,
            ),
            name="snipux-prefetch",
            daemon=True,
        ).start()
        requested = time.perf_counter()
        try:
            frame = self._registry.capture()
        except CaptureError as exc:
            # A failed capture must not take down the resident process,
            # same "a failure must not stop the rest" spirit CLAUDE.md
            # states for backends, applied one level up here -- but silently
            # returning to idle left a Print Screen press with no feedback
            # at all, indistinguishable from the key doing nothing.
            self._notify(str(exc), title="Snip failed", warning=True)
            return

        captured = time.perf_counter()
        geometries = (
            self._monitor_geometries
            if self._monitor_geometries is not None
            else self._real_monitor_geometries()
        )
        # SNX-58: the session type is detected here, never assumed, and
        # handed to open_overlay() rather than each call site re-deriving
        # it -- the same pattern build_default_registry() already uses for
        # picking capture backends. A client can't position its own window
        # on Wayland, which is what open_overlay()'s own docstring (and
        # OverlayWindow.show_on_screen's) covers; X11 keeps behaving
        # exactly as it did before this ticket.
        overlay = open_overlay(
            frame,
            geometries,
            wayland=detect_session_type() == "wayland",
            # Read fresh for each snip, the same reasoning `_on_captured`'s
            # own `load_review_window()` call uses -- the Settings toggle
            # must take effect on the very next capture, not just the next
            # launch.
            hints_enabled=setup_desktop.load_hints_enabled(),
            geometry_provider=self._geometry_provider,
            # So a delayed capture (SNX-50's re-grab) and Window/Full
            # screen mode inside the overlay itself have the same registry
            # the initial capture above used, rather than an inert default
            # that could never actually re-capture anything.
            registry=self._registry,
            # SNX-62: the one place `self._overlay` is cleared -- see
            # `_on_overlay_dismissed` and the guard above.
            on_dismissed=self._on_overlay_dismissed,
            # Fires only for a real capture, never for a cancelled snip --
            # see `OverlayWindow._report_capture`.
            on_captured=self._on_captured,
            # SNX-83: fires only when Pin is chosen from the destination
            # menu -- see `OverlayWindow._on_bar_pin`.
            on_pin_requested=self._on_pin_requested,
            # SNX-122: fires only for the record side of the chooser -- see
            # `_on_recording_requested`.
            on_recording_requested=self._on_recording_requested,
            # Enter fires the stage's primary action, and while a recording
            # is armed that is Record. Without it Enter fell through to the
            # stills path and copied a *screenshot* of the region.
            on_recording_start=self._begin_armed_recording,
            # The bar follows the armed region as its handles reframe it.
            on_recording_reframed=self._on_recording_reframed,
            # Choosing a fresh region on another Wayland output abandons
            # only the ready recording, not the whole capture session.
            on_recording_reselect=self._on_recording_reselect,
            # On multi-output Wayland the pointer may choose any one of the
            # stationary per-output surfaces. Keep the controller pointed
            # at that widget for outcome, recording chrome and cleanup.
            on_active_changed=self._on_overlay_activated,
        )
        # Stored on self, not left as a local: a parentless widget is fair
        # game for Python's GC to collect out from under the still-open
        # window otherwise, a known PyQt foot-gun. OverlayWindow manages
        # its own dismissal (Esc, Enter-to-copy, the bar's Copy/Save) and
        # closes itself; `_on_overlay_dismissed` is what tells this
        # controller that happened. open_overlay() already showed it (and
        # any Wayland multi-monitor veil companions), so there's no
        # separate .show() to call here.
        self._overlay = overlay
        self._note_slow_snip(requested, captured, time.perf_counter())

    def warm_first_snip(self) -> None:
        """Build one overlay nobody sees, so the first real one is as quick
        as every later one.

        The first overlay of a process pays for things the rest reuse: the
        first native window Qt creates on this platform, the toolbar's
        icons, the stylesheets every bar parses. Measured on Windows, the
        first snip after launch took about 250 ms to open and the ones
        after it about 120; with this done at startup the first matches
        the rest. It costs about 100 ms once, when nothing is waiting.

        Nothing is captured for it -- the overlay is built over a blank
        frame, never shown, and closed. Skipped if a snip is already open.
        """
        if self._overlay is not None:
            return
        blank = QImage(64, 64, QImage.Format.Format_RGB32)
        blank.fill(0)
        overlay = OverlayWindow(
            Frame(image=blank, logical_origin=QPointF(0, 0), logical_size=QSizeF(64, 64)),
            hints_enabled=False,
            geometry_provider=self._geometry_provider,
            registry=self._registry,
        )
        # The native window and one full paint are what the first real
        # overlay would otherwise be the one to wait for.
        overlay.winId()
        overlay.grab()
        overlay.close()
        overlay.deleteLater()

    # Above this, the wait between the shortcut and the frozen screen is
    # long enough to be felt. A desk of three 1440p monitors measures about
    # 80 ms, and about 200 ms for the first snip after launch.
    _SLOW_SNIP_MS = 300

    def _note_slow_snip(self, requested: float, captured: float, shown: float) -> None:
        """Keep how long the last snip took to open, and write it down when
        it was slow.

        "Snipping feels slow" used to be unanswerable: nothing recorded
        whether the time went on reading the screen or on building and
        showing the overlay, and the two have different causes. Every snip
        is timed; only a slow one reaches snipux.log, so the file a problem
        report attaches says which half it was.
        """
        capture_ms = (captured - requested) * 1000
        overlay_ms = (shown - captured) * 1000
        self.last_snip_timing_ms = {"capture": capture_ms, "overlay": overlay_ms}
        if capture_ms + overlay_ms >= self._SLOW_SNIP_MS:
            log.note(
                f"Note: slow snip: {capture_ms + overlay_ms:.0f} ms to open "
                f"(reading the screen {capture_ms:.0f} ms, "
                f"showing the overlay {overlay_ms:.0f} ms)"
            )

    def _on_overlay_activated(self, overlay: OverlayWindow) -> None:
        """Track the surface currently handling a Wayland capture session."""
        self._overlay = overlay

    def _on_recording_reselect(self) -> None:
        """Abandon an armed region so the same overlay can choose another."""
        if self._armed_recording is not None:
            _rect, _delay, _after, path = self._armed_recording
            Path(path).unlink(missing_ok=True)
            self._armed_recording = None
        self._teardown_recording_ui()

    def _on_captured(
        self, image, path, *, outcome: str | None = None, save_error: str | None = None
    ) -> None:
        """Open the review window for a finished snip, when it is turned on.

        Off unless asked for: the overlay already annotates in place, so a
        window after every capture is a change to the core flow rather than
        a default to inherit. Read fresh each time rather than cached at
        startup, so toggling it in Settings takes effect on the next snip
        instead of the next launch.

        A snip that could not be saved opens it whatever was asked for.

        `outcome` and `save_error` come with a save that was written after
        its overlay closed (`OverlayWindow._save_after_closing`): that
        overlay is no longer `self._overlay` to ask, and a newer snip's may
        be. Any other capture arrives while its overlay is still open, and
        the two are read from it.
        """
        # #85: a still with nowhere else to reopen it from goes on the tray's
        # Recent list. `path` is None for a clipboard-only destination --
        # there is nothing to reopen, so nothing is added.
        if path is not None:
            setup_desktop.add_recent_capture(path)
            # The picture is already in hand; without this the rebuild reads
            # it back out of the file it was just written to.
            history.remember_thumbnail(Path(path), image)
            self._rebuild_recent_menu()

        # The chooser is the authority: it is seeded from Settings when the
        # overlay opens, so its value is either what Settings says or what
        # the user changed it to for this snip. Either way it is the more
        # current answer.
        if outcome is None and self._overlay is not None:
            outcome, save_error = self._overlay.outcome, self._overlay.save_error
        if outcome is not None:
            opening_review = outcome == "review"
        else:
            opening_review = setup_desktop.load_review_window()
        if save_error is not None:
            # Whatever was chosen. The write failed after the overlay closed,
            # and on Wayland a window that has closed can no longer put
            # anything on the clipboard -- so the copy made in the file's
            # place may not have landed, and a window holding the picture is
            # the one place it certainly is. It does not say that its save
            # failed, so the notice does.
            self._notify_capture(None, save_error=save_error)
            opening_review = True

        if not opening_review:
            # Nothing else is about to appear, so this is the only
            # confirmation there will be -- see `_notify_capture`.
            self._notify_capture(path)
            return
        # A copy of the image, not the overlay's own: the overlay is about
        # to close, and `rendered_image()` hands back a QImage backed by
        # buffers it owns.
        page = ReviewWindow(image.copy(), saved_path=path)
        if save_error is not None:
            page.mark_unsaved()
        self._show_editor(page)

    def open_path(self, path: Path) -> None:
        """`snipux PATH`, here or forwarded over the socket: a recording
        opens in the player, anything else in the review window.

        Routed in the resident rather than only in the launching process,
        because a forwarded request carries nothing but the path.

        A file already open is shown where it is: a second editor over the
        same file could save over what the first one did to it.
        """
        if not path.is_file():
            self._warn(f"Could not open {path.name}: there is no file there.")
            return
        if self._editor is not None and self._editor.show_open(path):
            _present(self._editor)
        elif editor_for(path) == "video":
            self._open_player(path)
        else:
            self.open_image_path(path)

    def open_editor(self, editor: str = "image") -> None:
        """The editor window -- `snipux --editor`, the app launcher or the
        tray. `editor` is what an older launcher asked for, from when there
        were two; both are this one window now.
        """
        _present(self._editor_window())

    def _editor_window(self) -> EditorWindow:
        """The one editor window, made the first time something needs it.

        Held on `self`: a parentless widget is fair game for the GC while it
        is on screen. Let go when it is closed, and the pictures in it with
        it.
        """
        if self._editor is None:
            window = EditorWindow(recent=self._existing_recent_captures)
            window.exported.connect(self._on_player_exported)
            window.pageClosed.connect(_release_closed)
            window.closed.connect(self._forget_editor)
            self._editor = window
        return self._editor

    def _forget_editor(self) -> None:
        self._editor = None
        _release_closed()

    @property
    def _reviews(self) -> list[ReviewWindow]:
        return self._open_pages(ReviewWindow)

    @property
    def _players(self) -> list[PlayerWindow]:
        return self._open_pages(PlayerWindow)

    def _open_pages(self, kind: type) -> list:
        if self._editor is None:
            return []
        return [page for page in self._editor.pages if isinstance(page, kind)]

    def _show_editor(self, page: "ReviewWindow | PlayerWindow") -> None:
        """Show a screenshot or a recording in the editor window, beside
        whatever else is open in it: several snips in a row should leave
        several to go back to.
        """
        window = self._editor_window()
        window.add(page)
        _present(window)

    def _warn(self, message: str) -> None:
        self._notify(message, warning=True)

    def open_image_path(self, path: Path) -> None:
        """Open an image you already have in a fresh review window, with
        the full toolbar -- `snipux PATH`'s and a socket-forwarded PATH's
        own equivalent of `_on_captured`'s review branch.

        Added to whatever the editor window has open rather than put in its
        place: several files opened in a row should leave several open.

        `QImageReader` (rather than `QImage(path)` directly) is what makes
        a bad path -- missing, unreadable, not an image Qt recognises --
        reported by name instead of opening an empty window; nothing else
        here promises a format list of its own to keep in step with Qt's.
        """
        reader = QImageReader(str(path))
        image = reader.read()
        if image.isNull():
            self._warn(f"Could not open {path.name}: {reader.errorString()}")
            return
        self._show_editor(ReviewWindow(image, saved_path=path))

    def _on_pin_requested(self, image: QImage, rect: QRect) -> None:
        """SNX-83: build and show the pin `OverlayWindow._on_bar_pin` asked
        for, at exactly the selection's own rect.

        A copy of the image, not the overlay's own, for the same reason
        `_on_captured` copies before handing one to `ReviewWindow` -- the
        overlay is about to close, and `rendered_image()` hands back a
        `QImage` backed by buffers it owns.
        """
        pin = PinWindow(image.copy(), rect)
        # Held for the same reason `_editor` is -- a parentless widget is
        # fair game for the GC while its window is still on screen, and
        # several pins at once must each survive independently.
        self._pins.append(pin)
        pin.closed.connect(lambda w=pin: self._forget_pin(w))
        pin.show()

    def _forget_pin(self, window) -> None:
        if window in self._pins:
            self._pins.remove(window)
            _release_closed()

    def _notify_capture(self, path: "Path | None", *, save_error: str | None = None) -> None:
        """Confirm, through the tray, that a snip actually happened.

        The overlay has a toast of its own and the user never sees it.
        `copy()`/`save()` raise it and their callers immediately `close()`
        the window, and `OverlayWindow.hideEvent` takes the toast down with
        everything else -- so the confirmation is created and destroyed in
        the same turn of the event loop. That is invisible for every snip
        that dismisses, and worst for `instant`, which shows no bar, no
        overlay and no window at all: the screen simply flickers and the
        user is left to guess whether anything reached the clipboard.
        Reported as wanting "a notification or something to let us know we
        copied".

        Only when nothing else is about to appear. A snip headed for the
        review window announces itself by opening one, and a balloon saying
        so as well would be telling the user what they are already looking
        at.

        `path` is the file if one was written and None if the image went to
        the clipboard -- the same two cases `_on_captured` already receives
        and the only thing that changes the wording. The folder is named
        rather than the full path: it is the part that answers "where did
        that go", and a full path elides to uselessness in a balloon.
        """
        if save_error is not None:
            message = f"Could not save: {save_error}. The snip is open in the editor."
        elif path is None:
            message = "Copied to clipboard"
        else:
            message = f"Saved to {path.parent.name}/{path.name}"
        self._report_shortcut(message)

    def _on_update_action(self) -> None:
        """One menu item doing two jobs: it checks until a check has found
        something, and installs after that. Its label says which -- "Check
        for updates", then "Update to 1.2.0" -- so neither is a surprise.
        """
        if self._available_update is not None:
            self.install_available_update()
            return
        self.check_for_updates()

    def check_for_updates(self, opener=None, *, quiet: bool = False) -> None:
        """Ask GitHub whether there is a newer release, and say so.

        Off the UI thread (`updates.UpdateCheck`), because this is a network
        request and the tray menu must not hang on a proxy that is not
        answering. The reply comes back through a signal, so
        `_on_update_checked` runs here, on the thread that owns the tray.

        `opener` is passed only by tests, which must never reach the
        network.
        """
        if not quiet:
            self._report_shortcut("Checking for updates…")
        # No parent: AppController is a plain object, not a QObject, so
        # there is nothing here for Qt to own this. Held in an attribute
        # instead, for the same reason every window is -- a QObject with a
        # signal still to deliver is otherwise fair game for the collector,
        # and collecting it mid-emit is a crash rather than a missed
        # message.
        check = updates.UpdateCheck(opener)
        check.finished.connect(
            lambda release: self._on_update_checked(release, quiet=quiet)
        )
        self._update_check = check
        check.start()

    def check_for_updates_daily(self, opener=None) -> bool:
        """The once-a-day check, run when this process becomes resident.

        A stored date rather than a timer: snipux is open while it is being
        used and closed the rest of the time, so a timer set to fire every
        twenty-four hours would go off mid-session or never. The first
        launch after the day turns over is the moment that actually exists.

        Quiet, so it says nothing unless there is something to say. A
        notification every morning reading "you are up to date" is how a
        useful notice becomes one people learn to dismiss unread.
        """
        today = datetime.date.today().isoformat()
        if setup_desktop.load_update_checked_on() == today:
            return False
        # The date is written when an answer comes back
        # (`_on_update_checked`), not here: stamped before asking, a launch
        # with no network used up the day's check without making it.
        self.check_for_updates(opener, quiet=True)
        # Here because it is once a day at most, and by the launch after an
        # update the installer is done with the file it was run from.
        updates.remove_old_downloads()
        return True

    def _on_update_checked(self, release, *, quiet: bool = False) -> None:
        """Report what the check found, in the terms of the build that is
        actually running: a pip install upgrades itself, an installed build
        can download and run the new installer, and one that can do neither
        is told where to go instead.
        """
        self._update_check = None
        if release is None:
            if not quiet:
                self._report_shortcut(
                    "Could not check for updates. Try again when you are online."
                )
            return
        setup_desktop.save_update_checked_on(datetime.date.today().isoformat())
        if not updates.is_newer(release.version, __version__):
            if not quiet:
                self._report_shortcut(f"Snipux {__version__} is the newest version.")
            return

        self._available_update = release
        asset = platform.current.update_asset_name(release.version)
        if asset and release.asset(asset):
            # The one case where snipux can finish the job itself, so the
            # menu item stops asking a question and offers the answer.
            if self.update_action is not None:
                self.update_action.setText(f"Update to {release.version}")
            self._report_shortcut(
                f"Snipux {release.version} is available -- pick Update in the "
                "tray menu to install it."
            )
            return
        how = platform.current.manual_update_hint(release.version)
        self._report_shortcut(f"Snipux {release.version} is available. {how}")

    def install_available_update(self, opener=None, *, temp_dir: Path | None = None) -> None:
        """Download the release the check found, and hand it to the
        platform to apply.

        Off the UI thread, for the same reason the check is: this is tens of
        megabytes, and a tray menu frozen for the length of a download looks
        like a crash.

        Only a file the release published a SHA-256 for: what is downloaded
        is run silently, so one that cannot be checked is not fetched at
        all and the user is sent to the Releases page instead.

        `opener` and `temp_dir` are passed only by tests, which must reach
        neither the network nor the real temp directory.
        """
        if self._waiting_update is not None:
            # Asked for again: now, if nothing is in the way of it.
            busy = self._busy_with_a_recording()
            if busy is not None:
                self._report_shortcut(f"{busy} {self._UPDATE_WAITS}")
                return
            self._install_update(self._stop_waiting_for_update())
            return
        if self._update_download is not None:
            # A second click while the first is still arriving: two
            # downloads would race to replace the same file.
            self._report_shortcut("Still downloading the update…")
            return
        release = self._available_update
        asset = (
            platform.current.update_asset_name(release.version) if release else None
        )
        url = release.asset(asset) if (release and asset) else None
        if url is None:
            # Nothing to install after all -- fall back to asking.
            self.check_for_updates(opener)
            return

        sha256 = release.sha256(asset)
        if sha256 is None:
            self._report_shortcut(
                f"Snipux {release.version} cannot be verified from here, so it "
                "was not downloaded. Install it from the Releases page."
            )
            return

        self._report_shortcut(f"Downloading Snipux {release.version}…")
        updates.remove_old_downloads(temp_dir)
        destination = updates.new_download_dir(temp_dir) / asset
        download = updates.Download(url, destination, opener, sha256=sha256)
        download.finished.connect(self._on_update_downloaded)
        self._update_download = download
        download.start()

    def _on_update_downloaded(self, path) -> None:
        """Apply what was downloaded, and then get out of its way.

        `install_update` returning True means this process is about to be
        replaced -- an installer cannot write over an exe that is still
        running, and an AppImage that has been replaced is still the old
        version until it is started again -- so restarting is the last step
        of the update rather than something left for the user to work out.
        """
        download, self._update_download = self._update_download, None
        if path is None:
            if download is not None and download.result is updates.DownloadResult.MISMATCHED:
                self._report_shortcut(
                    "The update that was downloaded is not the file Snipux "
                    "published, so it was not installed. Try again, or install "
                    "it from the Releases page."
                )
                return
            self._report_shortcut(
                "Could not download the update. Try again when you are online."
            )
            return
        # Before installing rather than before the restart: on Windows
        # installing is what starts the program that closes this one.
        busy = self._busy_with_a_recording()
        if busy is not None:
            self._waiting_update = Path(path)
            self._update_timer.start()
            self._report_shortcut(f"{busy} {self._UPDATE_WAITS}")
            return
        self._install_update(Path(path))

    # How often a waiting update looks whether it can go ahead.
    _UPDATE_WAIT_MS = 3000
    _UPDATE_WAITS = "Snipux updates itself when you are done with it."

    def _stop_waiting_for_update(self) -> Path:
        path, self._waiting_update = self._waiting_update, None
        self._update_timer.stop()
        return path

    def _install_waiting_update(self) -> None:
        """Install the update a recording held up, once that is over.

        Not the moment it is: the recording is usually on screen then, in
        the editor, and this was asked for minutes ago. So the overlay, the
        editor and the finished bar all have to be gone too -- picking
        Update again does not wait for those.
        """
        if self._busy_with_a_recording() is not None or any(
            window is not None and window.isVisible()
            for window in (self._overlay, self._editor, self._settings, self._recording_hud)
        ):
            return
        self._install_update(self._stop_waiting_for_update())

    def _install_update(self, path: Path) -> None:
        try:
            going_ahead = platform.current.install_update(path)
        except platform.UpdateError as exc:
            # The platform's own sentence: it knows whether this was a full
            # disk or a folder it may not write to, and what to do about it.
            self._report_shortcut(str(exc))
            return
        if not going_ahead:
            self._report_shortcut(
                "Could not start the update. Install it from the Releases page."
            )
            return
        self._restart_into_update()

    def _restart_into_update(self) -> None:
        """Hand over to the version that was just installed.

        Stops listening *first*. A snipux started while this one still
        answers would do what every second launch does -- pass its request
        to the resident and exit -- and this one quits a moment later, so
        the update would end with nothing running at all. With the socket
        released the new one finds nobody home and becomes the resident,
        and there is never a moment with two.
        """
        release = self._available_update
        version = release.version if release is not None else ""
        # Asked before anything is let go of: a window that refuses to close
        # cancels the quit below, and by then this process would be one
        # nothing can reach, beside the one just started.
        for window in (self._settings, self._editor):
            if window is not None and window.isVisible() and not window.close():
                self._report_shortcut(
                    f"Snipux {version} is installed. Quit Snipux and open it "
                    "again to use it."
                )
                return
        self._transport.release()
        relaunched = platform.current.relaunch_after_update()
        if relaunched is None:
            # Not ours to restart: the installer that is now running closes
            # this process and starts the new one itself.
            self._report_shortcut("Updating Snipux…")
            self._quit()
            return
        if not relaunched:
            # Installed, and still running the old version. Listening
            # again, because otherwise the shortcut would start a second
            # snipux beside this one.
            try:
                if self._transport.try_claim():
                    self._listen()
            except ClaimError as exc:
                log.note(f"Note: {exc}")
            self._available_update = None
            if self.update_action is not None:
                self.update_action.setText("Check for updates")
            self._report_shortcut(
                f"Snipux {version} is installed but could not start on its "
                "own. Quit Snipux from the tray and open it again to use it."
            )
            return
        self._report_shortcut(f"Updated to Snipux {version}, restarting…")
        self._quit()

    def _open_player(self, path: Path) -> None:
        """Open a landed recording in the trim editor."""
        self._show_editor(PlayerWindow(path))

    def _on_player_exported(self, written: str) -> None:
        """An export is a capture like any other: it goes in Recent, where
        the recording it was cut from already is. Without this the only
        trace of a trimmed clip was a status line that faded in seconds.
        """
        setup_desktop.add_recent_capture(Path(written))
        self._rebuild_recent_menu()
        self._refresh_history_panel()

    def _on_recording_requested(
        self,
        rect: QRectF | None,
        delay: str,
        after: str = design.tokens.RECORD_AFTER_DEFAULT,
    ) -> bool:
        """*Arm* a recording of `rect` (absolute logical virtual-desktop
        coordinates, or None for the whole desktop) --
        `OverlayWindow._commit_selection`'s record branch calls this and
        closes itself right after, per SNX-122.

        Committing a selection used to start the backend on the spot, so
        there was no moment between "I have chosen what to record" and "it
        is recording" and the opening seconds of every recording were of
        the user getting ready. Arming splits those two into separate,
        deliberate acts: this method only decides *what* would be recorded
        and puts up a pill offering to start it. `_begin_armed_recording()`
        is the other half.

        `after` is `OverlayWindow.outcome` at the moment the selection was
        committed -- one of `tokens.RECORDING_AFTER`'s ids, record's own
        "then" vocabulary --
        carried through the armed tuple and into `_active_recording` so
        `_stop_recording()` knows, once the file is finally real, whether
        to land-and-copy or just land (recording.md ticket 9's
        `_land_recording`). Defaulting to `tokens.RECORD_AFTER_DEFAULT`
        keeps every caller that only ever passed `(rect, delay)` working
        unchanged.

        `delay` is carried unparsed and only turned into seconds in
        `_begin_armed_recording()`, which is the one place that needs a
        number -- `design.tokens.DELAYS` values ("No delay"/"3s"/"5s"/"10s")
        pass through overlay.py unparsed everywhere else.

        Returns whether the recording was armed. False is a refusal, already
        reported: the overlay has marked itself armed by the time it asks,
        and has to be told to stand down.
        """
        if self._recorder_registry is None:
            self._report_shortcut(self._recorder_unavailable_message)
            return False

        # `start_capture`'s re-entrancy guard only blocks a second overlay
        # while the first is genuinely still open -- and the record branch
        # of `_commit_selection` closes the overlay right after calling
        # this, which (via `_on_overlay_dismissed`) clears `self._overlay`
        # in the same call. So a second shortcut press, before this
        # recording is started or stopped, sails straight through
        # `start_capture` and lands here again. Overwriting the armed
        # tuple, countdown timer or `_active_recording` in that case would
        # strand whichever recording was already in flight -- so this
        # refuses the second request and says why, rather than silently
        # discarding the first one.
        if (
            self._armed_recording is not None
            or self._countdown_timer is not None
            or self._active_recording is not None
        ):
            self._report_shortcut(
                "Snipux is already recording, or about to start -- finish that "
                "recording before starting another."
            )
            return False

        # The real filename/save-folder convention only applies once the
        # recording lands (`_land_recording`) -- while it's in progress the
        # backend just needs somewhere to write, and that somewhere is the
        # one dedicated subdirectory `_sweep_recording_temp_dir`
        # knows to sweep on the next launch if this process dies first.
        # Reserved at arm time rather than at start so that a recording
        # which is armed and then cancelled leaves nothing behind but a
        # file this same sweep would collect anyway.
        try:
            tmp = tempfile.NamedTemporaryFile(
                suffix=".mp4", delete=False, dir=str(_recording_temp_dir())
            )
        except OSError as exc:
            self._report_shortcut(f"Could not start recording: {exc}")
            return False
        tmp.close()

        self._armed_recording = (rect, delay, after, tmp.name)
        self._show_recording_hud(rect)
        if self._recording_hud is None:
            # Nowhere to put a pill: no monitor geometry to place it
            # against, or a recorded area that covers every candidate spot.
            # The capture shortcut still starts it, so say so -- an armed
            # recording with no visible way to start would just look like
            # nothing happened.
            self._report_shortcut(
                "Ready to record -- press the capture shortcut to start."
            )
        return True

    def _show_recording_hud(self, rect: QRectF | None) -> None:
        """Put the pill up in its armed state, if there is anywhere to put
        it.

        Placement is computed once, here, and the pill then stays put for
        the whole of arming, counting down and recording -- a pill that
        jumped between those states would be harder to track than one that
        simply changes what it says.
        """
        self._recording_hud_clear_of_full_screen = False
        geometries = (
            self._monitor_geometries
            if self._monitor_geometries is not None
            else self._real_monitor_geometries()
        )
        # Where snipux cannot place a window of its own (Wayland), the ready
        # bar lives inside the overlay, as the stills bar does, and goes
        # with it when recording starts -- see `Platform.places_windows`.
        embedded = (
            not platform.current.places_windows()
            and self._overlay is not None
            and self._overlay.isVisible()
        )
        bar = self._build_recording_bar(
            self._overlay if embedded else None, reset_audio=True
        )
        placement = _place_recording_hud(rect, geometries, bar.sizeHint())
        if placement is None:
            bar.deleteLater()
            return

        self._recording_hud = bar
        # The anchor is the centre of the spot found for the bar, not its
        # top-left: the bar's width changes with its state, and rule 1 says
        # the centre is what must stay put -- both edges move symmetrically
        # or the bar appears to slide.
        self._recording_bar_anchor = QRectF(placement).center()
        self._reposition_recording_bar()
        bar.show()
        # Above the overlay, which is now still up so the region can be
        # reframed -- and which is itself a full-virtual-desktop
        # always-on-top window. Two always-on-top windows are ordered by
        # who was raised last, and the overlay was shown first, so without
        # this the bar is created, positioned and shown *behind* it: armed
        # correctly, invisible entirely. Reported as "still dont see the
        # recording option when i drag to record a region".
        bar.raise_()
        # Windows can keep the bar out of the recording outright
        # (SetWindowDisplayAffinity); everywhere else this answers False and
        # the placement above is what does the job. Called here, after
        # show(), because it needs a realised native window.
        platform.current.exclude_from_capture(bar)

    def _build_recording_bar(
        self, parent: QWidget | None, *, reset_audio: bool
    ) -> RecordingBar:
        """Build and wire one recording bar without showing or placing it.

        Hyprland needs two widgets across one recording flow: an embedded
        ready bar while the frozen overlay owns the screen, then a small
        compositor-placed top-level bar once that overlay closes.  Keeping
        their setup here makes that handoff preserve every control and the
        chosen destination/audio state.
        """
        bar = RecordingBar(parent)
        bar.set_ready()
        # Audio is the platform's answer, not the bar's: GNOME's screencast
        # has no audio option at all, so the control is offered inert with
        # the reason on it rather than hidden (divergences.md 2).
        # The last choice, shown on the icon before Record is pressed, so
        # what the bar says and what gets recorded agree. A source this
        # machine can no longer offer shows as what will really happen.
        if reset_audio and platform.current.audio_source_unavailable_reason(
            self._recording_audio
        ):
            self._recording_audio = design.tokens.AUDIO_DEFAULT
        bar.set_audio(self._recording_audio)
        bar.set_audio_enabled(platform.current.records_audio())
        if not platform.current.records_audio():
            bar.audio_control().setToolTip(platform.current.audio_unavailable_reason())
        bar.set_delay_available(True)
        if self._armed_recording is not None:
            _rect, delay, after, _path = self._armed_recording
            bar.set_destination(after)
            bar.set_delay(delay)
        # Glass over the frozen frame while the overlay holds the region up
        # for reframing; `_on_overlay_dismissed` takes it away again.
        if self._overlay is not None and self._overlay.isVisible():
            bar.set_backdrop_host(self._overlay)

        bar.startClicked.connect(self._begin_armed_recording)
        bar.destinationMenuRequested.connect(self._open_record_destination_menu)
        bar.delayClicked.connect(self._open_delay_menu)
        bar.audioClicked.connect(self._open_audio_menu)
        bar.cancelClicked.connect(self._cancel_armed_recording)
        bar.stopClicked.connect(self._stop_recording)
        bar.pauseClicked.connect(self._on_pause_clicked)
        bar.discardClicked.connect(self._on_discard_clicked)

        return bar

    def _on_recording_reframed(self, rect: QRectF) -> None:
        """The armed region was reframed on the overlay (`rect`, absolute
        logical): take the bar with it, the way the stills bar follows its
        selection.

        Where nothing clear of the new region fits, the bar stays where it
        was rather than vanishing mid-drag; `_show_recording_chrome` checks
        again with the region that is actually filmed.
        """
        bar = self._recording_hud
        if bar is None or self._armed_recording is None:
            return
        armed_rect, delay, after, path = self._armed_recording
        if armed_rect is None:
            # A full-screen recording has no region to follow.
            return
        self._armed_recording = (rect, delay, after, path)
        placement = _place_recording_hud(rect, self._bar_geometries(), bar.sizeHint())
        if placement is None:
            return
        self._recording_bar_anchor = QRectF(placement).center()
        self._reposition_recording_bar()

    def _bar_geometries(self) -> list[QRectF]:
        """The monitors a recording bar may be placed on, in absolute
        logical virtual-desktop coordinates."""
        return (
            self._monitor_geometries
            if self._monitor_geometries is not None
            else self._real_monitor_geometries()
        )

    def _elapsed_text(self) -> str:
        """The recorded time as the clock shows it, or "0:00" if nothing is
        running. One formatting rule, so the summary cannot disagree with
        the clock the user was just watching.

        Wall clock minus every paused span -- `_recording_paused_total`'s
        earlier ones, plus the one still running if a pause is live right
        now -- so pausing and resuming needs no separate "freeze the timer"
        mechanism: each second a pause continues, both terms grow by the
        same second and the reading does not move, which is exactly "stops
        while paused and resumes where it left off".
        """
        if self._recording_started_at is None:
            return "0:00"
        now = time.monotonic()
        paused = self._recording_paused_total
        if self._recording_paused_at is not None:
            paused += now - self._recording_paused_at
        elapsed = int(now - self._recording_started_at - paused)
        minutes, seconds = divmod(max(0, elapsed), 60)
        # Zero-padded, as the spec's clock is: a mono clock that gains a
        # digit at 10:00 shifts everything right of it, and the whole
        # argument for putting the clock left of Stop was that it does not.
        return f"{minutes:02d}:{seconds:02d}"

    def _pause_elapsed_text(self) -> str:
        """How long the *current* pause has run, for the Resume control's
        own growing "Resume · 0:12" -- distinct from `_elapsed_text()`,
        which is frozen for exactly as long as this one is counting up.
        """
        if self._recording_paused_at is None:
            return "0:00"
        elapsed = int(time.monotonic() - self._recording_paused_at)
        minutes, seconds = divmod(max(0, elapsed), 60)
        return f"{minutes:02d}:{seconds:02d}"

    def _show_finished_bar(
        self, landed: Path, elapsed: str, *, copied: bool = False
    ) -> None:
        """Show a top-centred summary of what was produced, with a way to
        bin it.

        The handoff's stage 6 asks the user to confirm a destination here.
        This does not: the destination was chosen in the chooser before
        recording started, and asking again after is asking the same
        question twice -- which the handoff itself objects to elsewhere.
        The common case is record, stop, paste, and a click in the middle
        of that is friction on the path most used.

        What is worth keeping from stage 6 is the other half: seeing what
        you got, and being able to throw away a bad take without going to
        find the file. So the file lands as it always did, and the bar
        stays for `DONE_LINGER_MS` carrying the summary and Discard. It
        moves away from the recorded region first: once Stop has been
        pressed it is a completion notification, not region controls, and
        top-centre is both predictable and clear of the captured content.
        """
        bar = self._recording_hud
        if bar is None:
            return
        screen = _screen_for(QRectF(bar.geometry()), self._bar_geometries())
        try:
            megabytes = landed.stat().st_size / (1024 * 1024)
            size = f"{megabytes:.1f} MB"
        except OSError:
            # The file landed and then went; say so rather than showing a
            # size that would be a guess.
            size = "size unknown"
        container = landed.suffix.lstrip(".") or "video"
        # Copy leaves the file in the temp dir and puts a *reference* on
        # the clipboard, so the summary says "copied" rather than naming a
        # container the user cannot go and find. Discard still works, and
        # still means what it says: the clipboard entry it leaves behind
        # pastes nothing, which is the correct outcome for a take the user
        # has just said they do not want.
        tail = "copied" if copied else container
        self._landed_recording = landed
        bar.set_done(f"{elapsed} · {size} · {tail}")
        bar.adjustSize()
        if screen is not None:
            usable = _usable_area_for(screen)
            self._recording_bar_anchor = QPointF(
                usable.center().x(),
                usable.top() + 12 + bar.height() / 2,
            )
        self._reposition_recording_bar()

        self._done_timer = QTimer()
        self._done_timer.setSingleShot(True)
        self._done_timer.timeout.connect(self._close_recording_bar)
        self._done_timer.start(design.tokens.FlowMetric.DONE_LINGER_MS)

    def _close_recording_bar(self) -> None:
        """Take the bar down and forget what it was describing."""
        if self._done_timer is not None:
            self._done_timer.stop()
            self._done_timer = None
        if self._recording_hud is not None:
            self._recording_hud.close()
            self._recording_hud = None
        self._recording_bar_anchor = None
        self._landed_recording = None

    def _on_discard_clicked(self) -> None:
        """Discard means two different things depending on when it is
        pressed, and the bar is the same widget for both.

        While recording, it stops and throws the temp file away. Once the
        file has landed, there is no recording left to stop and the thing
        to remove is the file itself -- deleting it here is the whole point
        of leaving the bar up, since the alternative is going to find it.
        """
        if self._active_recording is not None:
            self._discard_recording()
            return
        landed = self._landed_recording
        if landed is None:
            return
        try:
            landed.unlink(missing_ok=True)
        except OSError as exc:  # noqa: BLE001 - reported, not swallowed
            self._report_shortcut(f"Could not discard the recording: {exc}")
        else:
            self._report_shortcut(f"Recording discarded: {landed.name}")
        self._close_recording_bar()

    def _open_delay_menu(self) -> None:
        """The delay dropdown for an armed recording.

        Editable here, not just in the chooser, because this is the stage
        where a countdown actually matters -- the handoff gives this bar a
        delay control of its own for exactly that reason. Changing it
        rewrites the armed tuple rather than any stored preference: a
        per-snip override must not quietly become the user's setting.
        """
        bar = self._recording_hud
        if bar is None or self._armed_recording is None:
            return
        _rect, current, _after, _path = self._armed_recording
        if self._flow_menu_guard.blocks_reopen(bar.delay_control()):
            # The press that dismissed this menu, arriving at the
            # control underneath. See MenuReopenGuard.
            return
        rows = [(value, value, "", "", "") for value in design.tokens.DELAYS]
        menu = FlowMenu(
            rows, current, design.tokens.FlowMetric.MENU_W_DELAY,
            guard=self._flow_menu_guard,
        )
        menu.glass.set_host(self._overlay)

        def choose(value: str) -> None:
            if self._armed_recording is None:
                return
            rect, _delay, after, path = self._armed_recording
            self._armed_recording = (rect, value, after, path)
            if self._recording_hud is not None:
                self._recording_hud.set_delay(value)
                self._reposition_recording_bar()

        menu.chosen.connect(choose)
        control = bar.delay_control()
        # open_clear_of, like the audio and destination menus beside it:
        # open_below put the rows off the bottom of the screen whenever the
        # recording bar sat low, which is where it sits for a region near
        # the bottom edge.
        menu.open_clear_of(QRect(control.mapToGlobal(control.rect().topLeft()),
                                 control.size()))
        self._flow_menu = menu

    def _open_audio_menu(self) -> None:
        """The audio dropdown, opening *upward* so it never covers the
        region being recorded -- the one thing on screen the user is trying
        to look at.

        Every source is listed whatever the platform can do; the ones it
        cannot carry its reason and refuse to be chosen. Leaving them out
        would be the same lie the handoff forbids, told by omission.
        """
        bar = self._recording_hud
        if bar is None:
            return
        if self._flow_menu_guard.blocks_reopen(bar.audio_control()):
            # The press that dismissed this menu, arriving at the
            # control underneath. See MenuReopenGuard.
            return
        rows = [
            (identifier, label, note, "",
             platform.current.audio_source_unavailable_reason(identifier))
            for identifier, _icon, label, note in design.tokens.AUDIO_SOURCES
        ]
        menu = FlowMenu(
            rows, self._recording_audio,
            design.tokens.FlowMetric.MENU_W_AUDIO,
            guard=self._flow_menu_guard,
        )
        menu.glass.set_host(self._overlay)

        def choose(value: str) -> None:
            self._recording_audio = value
            setup_desktop.save_recording_audio(value)
            if self._recording_hud is not None:
                self._recording_hud.set_audio(value)

        menu.chosen.connect(choose)
        control = bar.audio_control()
        menu.open_clear_of(QRect(control.mapToGlobal(control.rect().topLeft()),
                                 control.size()))
        self._flow_menu = menu

    def _open_record_destination_menu(self) -> None:
        """The destination chip beside Record: what Stop does with this
        recording.

        A per-recording override, exactly like the delay menu beside it:
        choosing rewrites the armed tuple, never the stored preference --
        the chooser's own rule, that a choice made for one snip must not
        quietly become the user's setting.
        """
        bar = self._recording_hud
        if bar is None or self._armed_recording is None:
            return
        _rect, _delay, current, _path = self._armed_recording
        rows = [
            (identifier, label, note, "", "")
            for identifier, _glyph, label, note in design.tokens.RECORD_DESTINATIONS
        ]
        if self._flow_menu_guard.blocks_reopen(bar.destination_control()):
            # The press that dismissed this menu, arriving at the
            # control underneath. See MenuReopenGuard.
            return
        menu = FlowMenu(
            rows, current,
            FlowMenu.fitting_width(rows, design.tokens.FlowMetric.MENU_W_DEST),
            guard=self._flow_menu_guard,
        )
        menu.glass.set_host(self._overlay)

        def choose(value: str) -> None:
            if self._armed_recording is None:
                return
            rect, delay, _after, path = self._armed_recording
            self._armed_recording = (rect, delay, value, path)
            if self._recording_hud is not None:
                self._recording_hud.set_destination(value)
                self._reposition_recording_bar()

        menu.chosen.connect(choose)
        control = bar.destination_control()
        menu.open_clear_of(QRect(control.mapToGlobal(control.rect().topLeft()),
                                 control.size()))
        self._flow_menu = menu

    def _live_readout(self) -> str:
        """The trailing readout on a live recording: how big the file has
        got.

        The size is read from the file as it grows rather than estimated --
        the one number that answers "is this actually recording anything",
        which a clock counting up on its own does not. It is deliberately
        the same question `_check_recording_disk_space` is already asking
        of the same file every tick.
        """
        # The size alone: the audio control beside it is labelled with its
        # own source, and naming it twice on one bar reads as two different
        # facts rather than one.
        if self._active_recording is None:
            return ""
        _backend, path, _after = self._active_recording
        try:
            megabytes = Path(path).stat().st_size / (1024 * 1024)
        except OSError:
            return ""
        return f"{megabytes:.1f} MB"

    def _show_countdown(self, seconds: int, rect) -> None:
        """Put the count on the bar and, more importantly, inside the region.

        Inside is where the user is already looking: they are watching the
        thing about to be filmed, not the chrome beside it. The pill this
        replaces carried the count on itself, and the opening seconds of a
        recording were still of somebody glancing away from the frame.

        `rect` is only passed on the first tick, when the numeral is
        created; later ticks leave it where it was rather than recomputing
        a position that cannot have changed.
        """
        if self._recording_hud is not None:
            self._recording_hud.set_counting(seconds)
            self._reposition_recording_bar()

        if rect is None:
            if self._countdown_numeral is not None:
                self._countdown_numeral.set_seconds(seconds)
            return

        # A full-screen recording has no region to sit inside that is not
        # also the whole screen, and a numeral centred on the desktop would
        # be filmed. The bar's own count carries it in that case -- and
        # where a window cannot be placed at all, since the numeral is one.
        if not platform.current.places_windows():
            return
        if self._countdown_numeral is None:
            self._countdown_numeral = CountdownNumeral()
        self._countdown_numeral.set_seconds(seconds)
        self._countdown_numeral.show_centered_on(rect)

    def _hide_countdown(self) -> None:
        if self._countdown_numeral is not None:
            self._countdown_numeral.close()
            self._countdown_numeral = None

    def _reposition_recording_bar(self) -> None:
        """Keep the bar centred on its anchor as its width changes.

        Every state shows a different set of controls, so the bar is a
        different width in each. Rule 1 of the handoff is that a bar must
        not shift sideways between stages, and for a centred bar that means
        holding the *centre* while both edges move -- moving the top-left
        instead is what makes it look like it slid.
        """
        bar = self._recording_hud
        if bar is None or self._recording_bar_anchor is None:
            return
        bar.adjustSize()
        desired_size = QSize(bar.size())
        centre = QPointF(self._recording_bar_anchor)
        host = bar.parentWidget()
        if host is not None:
            # Embedded in the overlay: its coordinates, not the desktop's.
            centre = host.to_local_point(centre)
        top_left = QPoint(
            round(centre.x() - desired_size.width() / 2),
            round(centre.y() - desired_size.height() / 2),
        )
        bar.resize(desired_size)
        bar.move(top_left)
        if host is None and bar.isVisible() and not platform.current.places_windows():
            # Only when it has somewhere new to go. This runs on every tick
            # of a recording, and asking the compositor is two processes
            # started from the UI thread each time.
            wanted = (id(bar), top_left.x(), top_left.y(),
                      desired_size.width(), desired_size.height())
            if wanted != self._recording_bar_placed:
                if platform.current.place_recording_controls(bar, top_left, desired_size):
                    self._recording_bar_placed = wanted

    def _promote_embedded_recording_bar(self, rect: QRectF | None) -> None:
        """Replace the overlay-owned ready bar with live Hyprland controls.

        The old widget cannot survive its parent overlay closing.  A new
        top-level bar is only retained when the platform confirms it can
        place that exact window outside the recorded area.
        """
        bar = self._build_recording_bar(None, reset_audio=False)
        geometries = self._bar_geometries()
        placement_rect = rect
        if rect is None:
            focused = platform.current.active_screen_geometry()
            placement_rect = (
                QRectF(focused)
                if focused is not None
                else _screen_for(None, geometries)
            )
        placement = _place_recording_hud(
            placement_rect, geometries, bar.sizeHint()
        )
        if placement is None:
            bar.deleteLater()
            return
        self._recording_hud = bar
        self._recording_bar_anchor = QRectF(placement).center()
        self._reposition_recording_bar()
        desired_size = QSize(bar.size())
        top_left = QPoint(bar.x(), bar.y())
        if not platform.current.place_recording_controls(
            bar, top_left, desired_size
        ):
            bar.close()
            self._recording_hud = None
            self._recording_bar_anchor = None
            return
        bar.show()
        bar.raise_()
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        if rect is None:
            # `_place_recording_hud` was given the focused monitor as the
            # recorded rect, so a successful result is on another output.
            self._recording_hud_clear_of_full_screen = True
        platform.current.exclude_from_capture(bar)

    def _prepare_recording_frame(self, rect: QRectF) -> bool:
        """Build and map the live boundary at its final position."""
        if self._region_frame.is_showing():
            return True
        geometries = (
            self._monitor_geometries
            if self._monitor_geometries is not None
            else self._real_monitor_geometries()
        )
        single_frame = platform.current.uses_single_recording_frame_window()
        within = (
            _screen_for(rect, geometries)
            if platform.current.places_windows()
            else None
        )
        self._region_frame.prepare_around(
            rect,
            within=within,
            single_window=single_frame,
        )
        if not platform.current.show_recording_frame(
            self._region_frame.widgets()
        ):
            self._region_frame.close()
            return False
        for strip in self._region_frame.widgets():
            platform.current.exclude_from_capture(strip)
        return True

    def _begin_armed_recording(self) -> None:
        """Take an armed recording to the countdown, or straight to
        recording when no delay is set.

        "No delay" means exactly that, and starting at once is safe here in a
        way it would
        not have been before: `_place_recording_hud` guarantees the pill
        sits outside the recorded area, so clicking Start does not leave
        the pointer inside the frame. A delay of 3s/5s/10s is the user
        asking for preparation time on top of that, and gets a visible
        count -- the recording equivalent of `DelayCountdown`, shown on the
        pill itself rather than in a second widget.
        """
        if self._armed_recording is None:
            return
        # A countdown already running means Start has been pressed once
        # already: pressing it again must not build a second timer over
        # the first, which would strand the first one still counting
        # towards a recording nothing holds a handle to.
        if self._countdown_timer is not None:
            return
        rect, delay, _after, _path = self._armed_recording
        if delay == design.tokens.DELAYS[0]:
            self._start_armed_recording()
            return

        self._countdown_remaining = int(delay.rstrip("s"))
        self._show_countdown(self._countdown_remaining, rect)
        # No QObject parent -- `AppController` isn't one -- so the strong
        # Python reference this assignment creates is what keeps the timer
        # alive until it fires, the same role a parent would otherwise play.
        self._countdown_timer = QTimer()
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._tick_recording_countdown)
        self._countdown_timer.start()

    def _tick_recording_countdown(self) -> None:
        """One second of the pre-recording countdown."""
        self._countdown_remaining -= 1
        if self._countdown_remaining <= 0:
            self._stop_countdown_timer()
            self._start_armed_recording()
            return
        self._show_countdown(self._countdown_remaining, None)

    def _stop_countdown_timer(self) -> None:
        """Stop and drop the countdown timer, if one is running.

        Dropping the reference is what actually disposes of it -- see
        `_begin_armed_recording` on why the reference is the timer's only
        keeper -- and it doubles as the "is a countdown running" flag every
        other method here tests.
        """
        if self._countdown_timer is not None:
            self._countdown_timer.stop()
            self._countdown_timer = None
        self._countdown_remaining = 0

    def _cancel_armed_recording(self) -> None:
        """Throw away an armed or counting-down recording without ever
        starting a backend.

        Nothing has been recorded, so there is nothing to land and nothing
        to report but the cancellation itself. The reserved temp file is
        removed here rather than left for the next crash sweep, which
        cannot tell an abandoned reservation from a recording genuinely
        cut short.
        """
        if self._armed_recording is None:
            return
        _rect, _delay, _after, path = self._armed_recording
        self._armed_recording = None
        if self._overlay is not None:
            self._overlay.close()
        self._stop_countdown_timer()
        Path(path).unlink(missing_ok=True)
        self._teardown_recording_ui()
        self._report_shortcut("Recording cancelled.")

    def _start_armed_recording(self) -> None:
        """Actually start a backend on the armed rect -- the moment the
        recording stops being a plan.

        Reached from `_begin_armed_recording()` directly when no delay is
        set, and from `_tick_recording_countdown()` when one is.
        """
        if self._armed_recording is None:
            return
        rect, _delay, after, path = self._armed_recording
        self._armed_recording = None
        # The overlay has been up since the selection was committed so the
        # region could still be reframed, so *it* holds the rect that
        # matters -- not the one handed over at commit. Reading the one
        # from commit would film the rectangle first dragged and make the
        # ready stage's handles a lie.
        if self._overlay is not None:
            if rect is not None:
                reframed = self._overlay.absolute_selection()
                if reframed is not None:
                    rect = reframed
            promote_controls = (
                self._recording_hud is not None
                and self._recording_hud.parentWidget() is not None
            )
            if promote_controls:
                # Closing the overlay destroys its child bar immediately.
                # Forget that wrapper and map its live replacement before
                # the handoff fade.  The two overlap at the same anchor for
                # those few frames, so there is always a visible Stop and
                # the replacement cannot be lost in the overlay's close.
                self._recording_hud = None
                self._recording_bar_anchor = None
                self._promote_embedded_recording_bar(rect)
            # The overlay is a frozen, dimmed copy of this monitor. Fade its
            # chrome while leaving those pixels in place, then close the now
            # clean surface; removing the dimmed surface directly reads as a
            # whole-screen flash even when Hyprland maps every live control
            # at its final geometry.
            self._overlay.prepare_recording_handoff()
            # Down before the backend starts: from here the frozen frame it
            # paints would be what gets filmed.
            self._overlay.close()

        # The chrome goes up BEFORE the backend, not after. Starting a GNOME
        # screencast is a blocking D-Bus round trip -- measured at ~340ms on
        # this session -- and putting the outline up afterwards left the
        # screen carrying neither the overlay nor the recording frame for a
        # third of a second, with the UI thread wedged so nothing repainted.
        # That reads exactly as reported: a stall, then a flash as
        # everything arrives at once.
        #
        # Safe because none of it is inside the recorded area: the boundary
        # draws from `left - thickness` outwards, and `_place_recording_hud`
        # put the pill outside the frame to begin with. The one thing that
        # would be
        # filmed -- the pill during a full-screen recording -- is closed
        # here too, which is a frame earlier than it used to be rather than
        # later.
        self._show_recording_chrome(rect)
        try:
            backend, actual_path = self._start_recorder_responsively(rect, path)
        except Exception as exc:  # noqa: BLE001 - boundary: see below
            # `Exception`, not just `RecordingError`. The chrome went up
            # before this line, so anything that escapes here without being
            # caught leaves the red outline and a pill reading "Starting"
            # on screen for the rest of the session -- over a recording that
            # is not running, with no way to dismiss either. The registry
            # raises RecordingError, but `_RecorderStarter.run` catches bare
            # Exception and re-raises whatever it caught, and the
            # `available()` probe above runs backend code of its own.
            #
            # This is a boundary in CODE-STANDARDS' sense: it keeps the app
            # alive and it reports, through the same channel a RecordingError
            # would have used, so nothing is swallowed.
            #
            # Nothing was ever written to this placeholder path -- an
            # empty file left behind here isn't a discarded recording
            # for ticket 9 to clean up, it's a start that never
            # happened at all.
            Path(path).unlink(missing_ok=True)
            self._teardown_recording_ui()
            self._report_shortcut(
                str(exc) if isinstance(exc, RecordingError)
                else f"Could not start recording: {exc}"
            )
            return
        if actual_path != path:
            # The backend wrote somewhere else -- GNOME renames to
            # match the container it picked -- so the reserved
            # placeholder is an empty file nothing will ever write to.
            # Dropping it here rather than leaving it for the next
            # crash sweep matters because that sweep cannot tell it
            # apart from a recording genuinely cut short.
            Path(path).unlink(missing_ok=True)
        self._active_recording = (backend, actual_path, after)
        self._start_recording_ui()
        pending, self._pending_start_request = self._pending_start_request, None
        if pending == "discard":
            self._discard_recording()
        elif pending == "quit":
            self._save_before_quitting = True
            self._stop_recording()
        elif pending == "stop":
            # Asked for while the backend was still starting. Honoured now
            # rather than leaving a recording running that the user has
            # already said they do not want.
            self._stop_recording()

    def _start_recorder_responsively(self, rect: QRectF | None, path: str) -> tuple:
        """`registry.start()`, with the interface still alive while it runs.

        A nested event loop rather than restructuring the whole flow around
        a callback: every caller of `_start_armed_recording` -- the Start
        press, the countdown's last tick -- still gets a recording that is
        running by the time it returns, and so do the tests.

        The price of a nested loop is re-entrancy, so `_starting_recording`
        is set for its duration and the two things a user can reach in half
        a second both check it: `start_capture` (the global shortcut, the
        tray's Snip) and `_stop_recording` (the pill's Stop). A Stop
        pressed here is remembered rather than dropped -- see
        `_pending_start_request` -- because the honest answer to "stop"
        during start-up is to stop, not to ignore it.
        """
        # A source the bar greyed can still be the remembered choice if the
        # microphone went away after it was picked; record without sound
        # rather than fail the whole recording over it.
        audio = self._recording_audio
        if platform.current.audio_source_unavailable_reason(audio):
            audio = design.tokens.AUDIO_DEFAULT
        # Read here, per recording, and handed down: the recorders are
        # backends and do not read config themselves.
        options = RecordingOptions(
            frame_rate=setup_desktop.load_recording_frame_rate(),
            draw_cursor=setup_desktop.load_recording_draw_cursor(),
        )
        # Only when every backend that could run says it is safe. The
        # Windows recorder builds a QScreenCapture, a QMediaCaptureSession
        # and a QMediaRecorder in start(); created on a worker thread, they
        # refuse everything stop() later asks of them from the UI thread.
        # It also has no measured need for this -- the delay being fixed is
        # GNOME's D-Bus round trip, which Qt's local objects do not pay.
        if not all(
            backend.starts_off_thread
            for backend in self._recorder_registry.available()
        ):
            return self._recorder_registry.start(rect, path, audio, options)

        starter = _RecorderStarter(self._recorder_registry, rect, path, audio, options)
        loop = QEventLoop()
        starter.done.connect(loop.quit)

        self._starting_recording = True
        self._pending_start_request = None
        try:
            QThreadPool.globalInstance().start(starter.run)
            loop.exec()
            starter.wait_until_finished()
        finally:
            self._starting_recording = False

        if starter.error is not None:
            raise starter.error
        return starter.result

    def _show_recording_chrome(self, rect: QRectF | None) -> None:
        """Everything the user should *see* the moment a recording starts.

        Split out of `_start_recording_ui` so it can run before the
        backend's blocking start rather than after it -- see the call site
        for the third of a second that cost. Nothing here touches the
        clock: the elapsed time must be measured from when the recording
        genuinely began, not from when its outline appeared.
        """
        # A full-screen recording needs no outline: the region is the
        # screen, and a red border around the whole display would be both
        # useless and, on the edges, in the recording.
        if rect is not None:
            geometries = (
                self._monitor_geometries
                if self._monitor_geometries is not None
                else self._real_monitor_geometries()
            )
            if self._region_frame.is_showing() or self._prepare_recording_frame(rect):
                self._region_frame.reveal()
            if self._recording_hud is not None:
                # The region filmed is the last one reframed, and the bar
                # was last placed for whatever the drag passed through. Where
                # nothing clear of it fits, the bar comes down rather than be
                # filmed, and the note below says how to stop instead.
                placement = _place_recording_hud(
                    rect, geometries, self._recording_hud.sizeHint()
                )
                if placement is None:
                    self._recording_hud.close()
                    self._recording_hud = None
                    self._recording_bar_anchor = None
                else:
                    self._recording_bar_anchor = QRectF(placement).center()
            if self._recording_hud is not None:
                # "Starting", not "0:00". The button has been pressed and a
                # control still offering to do the thing it is doing invites
                # a second press -- but GNOME takes ~460ms to build its
                # capture pipeline, and a clock reading 0:00 through that is
                # a claim the recording has begun. It has not, so someone
                # who starts performing on it loses the opening half second.
                # The word says which of the two is true.
                self._recording_hud.set_live(_STARTING_LABEL, size="")
                # No backend is running yet to ask `can_pause` of --
                # `_start_recording_ui` restores the real answer the moment
                # one is. Nothing but greyed for this half-second window is
                # correct regardless of which backend ends up starting.
                self._recording_hud.set_pause_enabled(False)
                self._reposition_recording_bar()

        if (
            rect is None
            and self._recording_hud is not None
            and not self._recording_hud_clear_of_full_screen
        ):
            # A full-screen recording has no "outside the recorded area"
            # for the pill to sit in, so from here on it would film
            # itself. It is shown while armed and counting -- nothing is
            # being captured then, and a full-screen recording needs a
            # visible Start as much as any other -- and comes down at the
            # exact moment that stops being true. The tray tooltip carries
            # elapsed time from here, as it always did for this case.
            self._recording_hud.close()
            self._recording_hud = None

        if rect is None and self._recording_hud is not None:
            self._recording_hud.set_live(_STARTING_LABEL, size="")
            self._recording_hud.set_pause_enabled(False)
            self._reposition_recording_bar()

        if self._recording_hud is None:
            # No room for the bar, so no visible Stop. That happens when the
            # recorded area leaves nowhere to put one -- a whole monitor is
            # the ordinary case, since the bar may not be drawn on the
            # screen being filmed.
            #
            # What is left is a tray icon, a tooltip counting up, and on
            # GNOME the shell's own recording dot: enough to notice a
            # recording is running, not enough to do anything about it. So
            # the one thing that cannot be worked out by looking is said
            # out loud, once, naming the shortcut the user actually has.
            why = (
                "the bar is hidden because it would be in the recording"
                if platform.current.places_windows()
                else "this desktop won't let Snipux keep a bar out of the recording"
            )
            self._report_shortcut(
                f"Recording. Press {setup_desktop.load_shortcut()} or use the tray "
                f"to stop -- {why}."
            )

        # Showing a window maps it; it does not paint it. Both happen when
        # the event loop next runs, and the very next thing the caller does
        # is block it for a third of a second -- so without this the chrome
        # would arrive at the same moment it always did and moving it
        # earlier would have bought nothing.
        #
        # Pumped until the strips are genuinely exposed rather than once:
        # a single pass leaves seven separate always-on-top windows mapped
        # but not yet on screen. Bounded, because a compositor that never
        # exposes them must not stop the recording from starting -- and
        # cheap either way against a backend start an order of magnitude
        # longer.
        #
        # User input excluded deliberately: this is a repaint, not an
        # opportunity to press Stop on a recording that has not started.
        # `QElapsedTimer`, not `time.monotonic()`: this budget has nothing
        # to do with how long the recording has run, and reading the same
        # clock the elapsed time is measured from entangles the two -- it
        # consumed the scripted clock the tests hand `_elapsed_text`.
        budget = QElapsedTimer()
        budget.start()
        while True:
            QApplication.processEvents(
                QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            )
            if rect is None or self._region_frame.is_exposed():
                break
            if budget.elapsed() >= _CHROME_PAINT_BUDGET_MS:
                break

    def _start_recording_ui(self) -> None:
        """Start the clock and flip the tray, once a backend really has
        started (SNX-123 ticket 8).

        Called from `_start_armed_recording()`, right after
        `self._active_recording` is actually set -- so this never runs for
        a still-armed or still-counting recording. What the user *sees* went
        up earlier, in `_show_recording_chrome`.
        """
        self._recording_started_at = time.monotonic()
        self._recording_paused = False
        self._recording_paused_at = None
        self._recording_paused_total = 0.0

        if self._recording_hud is not None and self._active_recording is not None:
            backend, _path, _after = self._active_recording
            # The real answer, from the backend that actually started --
            # `_show_recording_chrome` could only grey this, since nothing
            # had started yet to ask.
            self._recording_hud.set_pause_enabled(backend.can_pause)
            self._recording_hud.pause_control().setToolTip(
                "" if backend.can_pause else (backend.pause_unavailable_reason() or "")
            )

        # No QObject parent -- see `_recording_elapsed_timer`'s own
        # docstring in __init__.
        self._recording_elapsed_timer = QTimer()
        self._recording_elapsed_timer.setInterval(1000)
        self._recording_elapsed_timer.timeout.connect(self._on_recording_tick)
        self._recording_elapsed_timer.start()
        self._watch_for_termination()

        # Not gated on `self._tray_available`: every other piece of tray
        # state this class builds (`setContextMenu`, the icon itself) is
        # likewise built unconditionally, only `.show()` is gated -- an
        # icon/tooltip update on a tray icon nobody sees is harmless the
        # same way.
        self._tray_icon.setIcon(self._recording_tray_icon)
        # Same "flip it wherever the tray icon flips" reasoning as the icon
        # itself -- see the tray menu's own construction comment.
        self.discard_action.setEnabled(True)
        # Snip already stops a running recording (`start_capture`), and
        # where no bar can stay up (Wayland) the tray is the only thing to
        # click -- so it says what it will do.
        self.snip_action.setText("Stop recording")

        # Ticked once immediately, not just on the timer's first firing a
        # second from now -- a recording stopped inside that first second
        # should still have shown 0:00 somewhere, not nothing at all.
        self._on_recording_tick()

    def _teardown_recording_ui(self, *, keep_bar: bool = False) -> None:
        """Undo everything `_start_recording_ui` brought up.

        Called unconditionally from `_stop_recording()`, regardless of
        whether `backend.stop()` itself goes on to succeed -- the stop
        control should feel instant even though the backend call behind it
        may still be draining for a few seconds on Windows (see
        `_stopping_recording`'s docstring), so the visible state is torn
        down before that call is even made.
        """
        if self._recording_elapsed_timer is not None:
            self._recording_elapsed_timer.stop()
            self._recording_elapsed_timer = None
        # Belt and braces: a stop arriving while a countdown is somehow
        # still running must not leave that timer to fire into a
        # torn-down recording.
        self._stop_countdown_timer()
        # The outline goes whatever happens to the bar. It describes a
        # recording that is over, and `keep_bar=True` deliberately leaves
        # the bar standing afterwards -- hanging the outline off that would
        # leave a red rectangle around nothing until the bar timed out.
        self._region_frame.close()
        if not keep_bar and self._recording_hud is not None:
            self._recording_hud.close()
            self._recording_hud = None
            self._recording_bar_anchor = None
        self._recording_hud_clear_of_full_screen = False
        self._hide_countdown()
        self._recording_started_at = None
        self._recording_paused = False
        self._recording_paused_at = None
        self._recording_paused_total = 0.0
        self._tray_icon.setIcon(self._idle_tray_icon)
        self._tray_icon.setToolTip("")
        self.discard_action.setEnabled(False)
        self.snip_action.setText("Snip")

    def _on_recording_tick(self) -> None:
        """Push the current elapsed time to every surface that shows it:
        the tray tooltip -- the one surface that survives both a
        full-screen recording (the HUD structurally can't, by
        `_place_recording_hud`'s own design) and a machine with no tray at
        all can still set harmlessly -- and the HUD's own label, when one
        is showing.

        A region recording on a machine with no tray (`_tray_available` is
        False, so nobody can see that tooltip) *and* no room for the HUD
        (`_place_recording_hud` found none) would otherwise show elapsed
        time nowhere at all -- both surfaces individually optional, but the
        acceptance criterion isn't. stdout is the same last-resort fallback
        `_report_shortcut` already uses for "no tray to hang a message on"
        (SNX-54), applied here so that combination is never silent.
        """
        self._report_recorder_warning()
        # A recorder that has died is not recording, whatever the clock
        # says. Nothing used to look: the bar went on counting until Stop,
        # which then called the wreckage a saved recording.
        if self._active_recording is not None:
            backend = self._active_recording[0]
            if not backend.is_running():
                self._stop_recording()
                return
        text = self._elapsed_text()
        self._tray_icon.setToolTip(
            f"Paused · {text}" if self._recording_paused else text
        )
        if self._recording_hud is not None:
            if self._recording_paused:
                # `set_live` would also reset the Pause control back to
                # "Pause" -- `set_paused` is the one call that only moves
                # the clock (frozen, by `_elapsed_text()`'s own paused-time
                # subtraction) and grows the Resume label's own count.
                self._recording_hud.set_paused(text, self._pause_elapsed_text())
            else:
                self._recording_hud.set_live(text, size=self._live_readout())
            self._reposition_recording_bar()
        elif not self._tray_shown:
            print(f"Snipux is recording -- {text}")

        self._check_recording_disk_space()

    def _report_recorder_warning(self) -> None:
        if self._active_recording is None:
            return
        warning = self._active_recording[0].take_warning()
        if warning is not None:
            self._report_shortcut(warning)

    def _check_recording_disk_space(self) -> None:
        """Stop the active recording if the filesystem its temp file is
        actually growing on has dropped below
        `design.tokens.RECORDING_MIN_FREE_BYTES` free (recording.md ticket
        9) -- piggybacked on `_on_recording_tick`'s existing once-a-second
        timer rather than a second one of its own.

        Stats `Path(path).parent` -- `_recording_temp_dir()`, i.e.
        `tempfile.gettempdir()/snipux-recording` -- not the save folder
        `_land_recording` eventually moves into. The save folder is where
        the *finished* file ends up, but the file that's growing while a
        recording is in progress lives under system temp, which is
        routinely a separate, smaller filesystem (a tmpfs mount is the
        common case) -- checking the save folder's free space would miss
        that partition filling up entirely.

        `self._disk_usage` is the constructor-injected factory (defaulting
        to `shutil.disk_usage`, set in `__init__`) so a test can report an
        arbitrarily low `.free` without touching a real disk -- the same
        'factory the test can swap' shape `WindowsRecorderBackend` already
        uses for its Qt objects.

        A failure to stat the temp dir here is a silent no-op rather than
        something this method reports -- `_recording_temp_dir()` creates it
        on demand and a recording can't be active without it, so a stat
        failure here would mean something stranger than "not there yet".
        """
        if self._active_recording is None:
            return
        _backend, path, _after = self._active_recording
        try:
            free = self._disk_usage(str(Path(path).parent)).free
        except OSError:
            return
        if free >= design.tokens.RECORDING_MIN_FREE_BYTES:
            return
        self._stop_recording(reason="Recording stopped: running low on disk space.")

    def _on_pause_clicked(self) -> None:
        """The HUD's own Pause/Resume control -- one signal for both,
        the same shape `_on_discard_clicked` already routes by state
        rather than needing two.

        A click reaching here with no active recording (the Starting
        window, or a race with a stop already unwinding) is a no-op:
        the control is disabled through that window
        (`_show_recording_chrome`/`_start_recording_ui`), so a genuine
        click can only land once a backend really is running.
        """
        if self._active_recording is None or self._stopping_recording:
            # A stop running on a worker thread owns the backend until it
            # reports back; a pause from here would race it.
            return
        backend, _path, _after = self._active_recording
        if self._recording_paused:
            try:
                backend.resume()
            except Exception as exc:  # noqa: BLE001 - reported, not swallowed
                # On Linux a resume starts a new piece, which can fail like
                # any start. Everything before the pause is intact, so it is
                # stopped and kept rather than left paused on nothing.
                self._report_shortcut(f"Resuming the recording failed: {exc}")
                self._stop_recording()
                return
            self._recording_paused_total += time.monotonic() - self._recording_paused_at
            self._recording_paused_at = None
            self._recording_paused = False
        else:
            try:
                paused = backend.pause()
            except Exception as exc:  # noqa: BLE001 - reported, not swallowed
                # On GNOME a pause ends a piece, and a screencast that has
                # died cannot be ended. There is nothing left running.
                self._report_shortcut(f"Pausing the recording failed: {exc}")
                self._stop_recording()
                return
            if not paused:
                # Qt's own `QMediaRecorder.pause()` is allowed to do
                # nothing where the backend beneath it can't honour it --
                # `WindowsRecorderBackend.pause()` already checked
                # `recorderState()` rather than trusting the call, and this
                # is that check's other half: still recording, said so,
                # never shown as paused.
                self._report_shortcut("This recording can't be paused.")
                return
            self._recording_paused = True
            self._recording_paused_at = time.monotonic()
        if self._recording_hud is not None:
            if self._recording_paused:
                self._recording_hud.set_paused(
                    self._elapsed_text(), self._pause_elapsed_text()
                )
            else:
                self._recording_hud.set_live(self._elapsed_text(), size=self._live_readout())
            self._reposition_recording_bar()

    def _stop_recording(self, *, reason: str | None = None) -> None:
        """Stop the in-progress recording, if there is one -- wired as the
        HUD's own `on_stop` callback and reached via `start_capture()`
        whenever the capture hotkey fires mid-recording (SNX-123 ticket 8),
        and by `_check_recording_disk_space()` above when free space runs
        low.

        `reason`, when given (only `_check_recording_disk_space()` passes
        one), is folded into the one toast `_land_recording` shows instead
        of `_land_recording`'s usual "Recording saved to ..." message --
        without this, a low-disk stop would show two tray notifications
        back to back for the same event (the landed-file message, then a
        separate low-disk message), and depending on the OS's notification
        stacking the first can be clipped before it's read. A failed stop
        or a failed landing reports its own failure instead and `reason` is
        dropped on the floor -- there is no "saved to" to fold it into.

        A request to stop with nothing recording is a no-op, not an error
        -- `_teardown_recording_ui()`/`backend.stop()` are independent
        steps, and `backend.stop()`'s own failure is reported rather than
        raised, the same "a failure must not stop the rest" rule CLAUDE.md
        states for capture backends, applied here. Landing the file
        (`_land_recording`, recording.md ticket 9) only happens once
        `backend.stop()` has actually returned without raising -- a backend
        that failed to stop cleanly gets no promise made about the state
        of its output file. Landing itself can also fail -- `shutil.move`
        into the save folder is a real cross-filesystem copy whenever the
        temp dir and save folder don't share a mount, which needs free
        space precisely in the low-disk scenario this ticket is about -- so
        that failure is reported the same way rather than left to escape
        this Qt slot uncaught.

        The `_stopping_recording` re-entrancy check lives here, at the one
        place `backend.stop()` is actually called, rather than at each of
        this method's call sites (`start_capture()`'s hotkey path and the
        HUD's own `mousePressEvent`) -- a request that lands through either
        one while a `_stop_recording()` call is already unwinding must be a
        no-op, not a second `backend.stop()` while the first is still in
        flight (see the attribute's own docstring in `__init__`), and
        checking it once here is what makes that true for every caller
        instead of only the ones that remember to ask first. The same
        guard is what keeps this from racing `_discard_recording()` over
        the same in-flight recording.

        `_active_recording` is cleared only after landing has already run
        (or, for "gif", after `backend.stop()` has -- see
        `_land_recording_as_gif`) -- the ordering ticket 9 needs so that
        anything this same call graph could still reach (a second
        `_stop_recording`, a discard, another low-disk tick) never sees "no
        recording active" while the file is still mid-move.
        """
        if self._starting_recording:
            # Pressed during the backend's start-up. There is nothing to
            # stop yet, so this is remembered and acted on the moment
            # there is -- dropping it would make Stop do nothing at the
            # one time a user is most likely to press it, having just
            # watched half a second go by.
            self._pending_start_request = "stop"
            return
        if self._stopping_recording or self._active_recording is None:
            return
        self._stopping_recording = True
        backend, path, after = self._active_recording
        landed = None
        stopped = True
        # Both flags are reset in `finally`. Left set by an exception, they
        # made every later hotkey press reach the early return above and do
        # nothing until snipux was restarted.
        try:
            # Read before the teardown clears it -- the summary needs to say
            # how long the recording ran, and by the time the file has
            # landed there is nothing left that knows.
            elapsed = self._elapsed_text()
            self._teardown_recording_ui(keep_bar=True)
            self._show_saving_bar()
            try:
                try:
                    self._stop_recorder_responsively(backend)
                finally:
                    # Asked after the wait: Quit may have come during it.
                    if self._save_before_quitting:
                        after = "save"
            except RecordingPartsError as exc:
                stopped = False
                self._keep_recording_parts(exc)
            except Exception as exc:  # noqa: BLE001 - reported, not swallowed
                self._report_failed_take("Stopping the recording failed", exc, path)
                stopped = False
            else:
                # "gif" lands asynchronously (`_land_recording_as_gif` runs
                # ffmpeg as a `QProcess`), so it cannot hand back a path
                # here the way every other destination does -- it reports
                # its own toast and finished bar once the convert finishes.
                if after != "gif":
                    try:
                        landed = self._land_recording(path, after, reason=reason)
                    except Exception as exc:  # noqa: BLE001 - reported, not swallowed
                        self._report_failed_take("Saving the recording failed", exc, path)
            self._report_recorder_warning()
        finally:
            self._active_recording = None
            self._stopping_recording = False
            self._save_before_quitting = False
            self._stop_watching_for_termination()

        if stopped and after == "gif":
            self._land_recording_as_gif(Path(path), elapsed, reason=reason)
        elif landed is None or after == "open":
            # The player/editor is already the visible completion state for
            # Open.  Leaving the compact Done bar behind it added a second
            # temporary popup whose only control could delete the file the
            # editor had just opened.
            self._close_recording_bar()
        else:
            self._show_finished_bar(landed, elapsed, copied=after == "instant")

    def _stop_recorder_responsively(self, backend) -> None:
        """`backend.stop()`, with the interface still alive while it runs
        if the backend says its stop can be slow.

        The same nested event loop as `_start_recorder_responsively`, for
        the same reason: `_stop_recording` still returns with the file
        landed, so its callers and its error handling are unchanged, and a
        failure is re-raised here on the UI thread exactly as an inline
        `stop()` would have raised it.

        Re-entrancy is `_stopping_recording`'s job, which is already set:
        a second Stop, the shortcut and Discard all reach its check and do
        nothing, so the recording being saved is neither stopped twice nor
        deleted. Quitting ends the nested loop early, so the wait below is
        what keeps the file from being moved before it is finished -- the
        app leaves once it has landed.

        A backend that has not opted in stops inline. Windows' recorder is
        QObjects owned by this thread, and its stop was measured at
        22-49ms.
        """
        if not backend.stops_off_thread:
            backend.stop()
            return

        stopper = _RecorderStopper(backend)
        loop = QEventLoop()
        stopper.done.connect(loop.quit)
        QThreadPool.globalInstance().start(stopper.run)
        loop.exec()
        stopper.wait_until_finished()
        if stopper.error is not None:
            raise stopper.error

    def _show_saving_bar(self) -> None:
        """Put "Saving…" on the bar, on screen, before `backend.stop()`.

        An inline `stop()` blocks this thread until the file is finished,
        and nothing paints while it does, so whatever the bar reads when
        the call begins is what it reads until it ends -- and that was the
        running clock beside a Stop button that had already been pressed.
        That is tens of milliseconds on Windows (measured). The Linux
        recorders, which can take seconds, stop on a worker instead (see
        `_stop_recorder_responsively`) and this is what the bar reads
        throughout.
        """
        bar = self._recording_hud
        if bar is None:
            return
        bar.set_saving()
        self._reposition_recording_bar()
        # repaint(), not update(): update() only schedules a paint for the
        # next turn of the event loop, and the next turn is after stop().
        # The layout is activated first for the same reason -- the controls
        # the new state shows are otherwise placed by a queued event.
        bar.layout().activate()
        bar.repaint()

    def _report_failed_take(self, what: str, exc: object, path) -> None:
        """Say a recording went wrong and where what there is of it is now.

        Both halves: a message without a path left the user with a
        recording they could not find, in a folder that was emptied the
        next time snipux started.
        """
        kept = _keep_take(Path(path))
        if kept is None:
            self._report_shortcut(f"{what}: {exc}")
            return
        setup_desktop.add_recent_capture(kept)
        self._rebuild_recent_menu()
        self._report_shortcut(f"{what}: {exc}. What was recorded is at {kept}")

    def _keep_recording_parts(self, error: RecordingPartsError) -> None:
        """A recording whose pieces could not be joined, or whose last one
        could not be ended: save each into the recordings folder on its
        own, numbered, rather than lose any. Each piece is a recording of
        its stretch, and the sound recorded beside one is kept beside it.
        """
        pieces = [
            (f"(part {index})" if len(error.parts) > 1 else "", Path(part))
            for index, part in enumerate(error.parts, 1)
        ]
        pieces += [
            (f"(sound {index})" if len(error.sound) > 1 else "(sound)", Path(part))
            for index, part in enumerate(error.sound, 1)
        ]
        videos = {Path(part) for part in error.parts}
        kept: list[Path] = []
        stuck = [(tag, source) for tag, source in pieces if self._has_content(source)]
        total = len(stuck)
        for folder in (setup_desktop.load_recording_folder, _recovered_folder):
            if not stuck:
                break
            try:
                # One name for the set, so the parts sort together.
                named = _unused_recording_path(folder(), "webm")
            except (OSError, ValueError) as exc:
                log.note(f"Note: the recording's parts could not be kept there: {exc}")
                continue
            pending, stuck = stuck, []
            for tag, source in pending:
                stem = f"{named.stem} {tag}".strip()
                destination = named.with_name(f"{stem}{source.suffix}")
                number = 2
                while destination.exists():
                    destination = named.with_name(f"{stem} ({number}){source.suffix}")
                    number += 1
                try:
                    _move_whole(source, destination)
                except OSError as exc:
                    log.note(f"Note: {source} could not be moved: {exc}")
                    stuck.append((tag, source))
                    continue
                if source in videos:
                    setup_desktop.add_recent_capture(destination)
                kept.append(destination)
        self._rebuild_recent_menu()
        if not total:
            self._report_shortcut(f"Stopping the recording failed: {error}")
            return
        where = " and ".join(
            str(folder)
            for folder in sorted({*(path.parent for path in kept),
                                  *(source.parent for _tag, source in stuck)})
        )
        if stuck:
            self._report_shortcut(
                "The recording could not be finished, and not all of it could be "
                f"moved. What there is of it is in {where}."
            )
        elif len(error.parts) == 1:
            self._report_shortcut(
                f"The recording could not be finished ({error}). What was recorded "
                f"is at {kept[0]}"
            )
        else:
            self._report_shortcut(
                f"The recording's pieces could not be joined, so its {total} "
                f"parts were saved separately in {where}."
            )

    @staticmethod
    def _has_content(path: Path) -> bool:
        try:
            return path.stat().st_size > 0
        except OSError:
            return False

    def _land_recording(
        self, path: str, after: str, *, reason: str | None = None
    ) -> Path:
        """Carry out whichever destination `after` names for a just-stopped
        recording sitting at its temp `path`.

        The two destinations are genuine alternatives now. This used to
        move the file into the save folder *unconditionally* and only then
        consider `after`, so "copy to the clipboard" also left a file
        behind -- in the stills folder, under the stills filename pattern,
        so a video landed as "Screenshot from ....mp4" among actual
        screenshots. A user who asked for the clipboard got a file they
        were never told about, and "save" took credit for a move that had
        already happened whatever they picked.

        **Save** moves into `setup_desktop.load_recording_folder()` under
        `setup_desktop.load_recording_filename_pattern()` -- recording's
        own folder and own pattern, not the stills ones it used to borrow.

        **Instant** copies and keeps nothing in the recordings folder. The
        file stays under `_recording_temp_dir()`, which is not a detail that
        can be tidied away: `copy_file_to_clipboard` puts a *reference* on
        the clipboard, not the video's bytes, so deleting the file would
        leave the user holding a clipboard entry that pastes nothing. It
        goes into `_COPIED_FOLDER` there, which is how the next launch knows
        to delete it rather than recover it as a recording that was lost --
        and the next launch is the longest a clipboard reference could
        plausibly outlive the session that made it anyway.

        `reason` is `_stop_recording()`'s low-disk message, when this call
        came from `_check_recording_disk_space()` -- folded into the one
        toast this method shows instead of the plain "Recording saved to
        ..." wording, so a low-disk stop still says where the file went
        without a second, separate notification for the same event.

        Called only from `_stop_recording()`, once `backend.stop()` has
        already returned without raising -- or from `_land_recording_as_gif`'s
        own no-encoder fallback, which only runs once that has already been
        true -- never from `_discard_recording()`, which deletes the temp
        file outright instead of landing it. Raises
        `OSError` uncaught -- a move into a nearly-full save folder is
        exactly the failure ticket 9 needs reported, and `_stop_recording`
        is what catches it, keeps the recording (`_keep_take`) and says
        where; on that path this method leaves it whole at `path`.
        """
        if after == "instant":
            taken = Path(path)
            path = self._move_aside_for_clipboard(taken)
            try:
                finish_recording(path, after)
            except Exception:
                # Where the caller looks for a recording that did not land.
                if path != taken:
                    os.replace(path, taken)
                raise
            # The recording wording, not the stills one (locked capture-flow
            # handoff): a video goes on the clipboard as a file *reference*,
            # so it pastes into a file manager, a chat or an upload field and
            # does nothing at all in an image editor or a text box. "Copied
            # to the clipboard" is true and tells the user nothing about
            # which of those will work -- it is what produced "looks like its
            # in my clip board but its hard to know that".
            copied = design.tokens.DESTINATION_WORDING["instant"]["record"][2]
            if reason is not None:
                self._report_shortcut(f"{reason} {copied}.")
            else:
                self._report_shortcut(f"{copied}.")
            # The temp file, which is what the clipboard reference points
            # at. Handed back for the same reason a saved one is: the
            # finished bar has to be able to say how big it was and offer
            # to bin it, and Copy is the *default* destination -- returning
            # nothing here is why that bar never appeared for the
            # destination most recordings actually use.
            return Path(path)

        # The extension comes from the file that actually exists rather
        # than a fixed "mp4": the backend chose the container (GNOME writes
        # WebM whatever path it was handed), and landing VP8 under a .mp4
        # name misreports it to every player and file manager downstream.
        extension = Path(path).suffix.lstrip(".") or "mp4"
        destination = _unused_recording_path(
            setup_desktop.load_recording_folder(), extension
        )
        _move_whole(Path(path), destination)
        finish_recording(destination, after)
        # #85: "save" and "open" both leave a real file in the recordings
        # folder -- "instant" returned above before reaching here, since a
        # clipboard reference has nothing for the Recent section to reopen.
        setup_desktop.add_recent_capture(destination)
        self._rebuild_recent_menu()
        if after == "open":
            self._open_player(destination)
        landed = destination
        if reason is not None:
            self._report_shortcut(f"{reason} Saved to {destination}")
        else:
            self._report_shortcut(f"Recording saved to {destination}")
        return landed

    @staticmethod
    def _move_aside_for_clipboard(path: Path) -> Path:
        """Put a copied recording where the next launch will not take it for
        one that was lost. A rename within the folder; if even that fails
        the file stays put, and the worst of it is being recovered once."""
        try:
            folder = path.parent / _COPIED_FOLDER
            folder.mkdir(exist_ok=True)
            moved = folder / path.name
            os.replace(path, moved)
            return moved
        except OSError as exc:
            log.note(f"Note: {path} could not be moved aside: {exc}")
            return path

    def _land_recording_as_gif(
        self, source: Path, elapsed: str, *, reason: str | None
    ) -> None:
        """The "gif" destination's `_land_recording`: convert instead of
        move, through the player's own exporters rather than a second
        ffmpeg invocation -- the encoder gains a better palette or frame
        rate, a GIF landed this way gets it too, for free. `GifExporter`
        where there is no system ffmpeg, so this always has an encoder.

        Asynchronous, unlike every other destination: encoding even a short
        clip is seconds, not milliseconds, and neither exporter holds the
        interface up for them. It cannot hand back a landed path the way
        `_land_recording` does, so `_stop_recording()` calls this instead of
        showing the finished bar itself -- `_on_gif_landed` and
        `_on_gif_land_failed` do that once it has actually finished.

        Reached only once `backend.stop()` has already returned without
        raising, same as `_land_recording`. A conversion that cannot start
        falls back to landing the plain recording rather than losing the
        take.
        """
        destination = exporter = None
        problem = ""
        try:
            destination = _unused_recording_path(
                setup_desktop.load_recording_folder(), "gif"
            )
            state = TrimState(
                duration=_GIF_LAND_DURATION_CAP_S,
                start=0.0,
                end=_GIF_LAND_DURATION_CAP_S,
            )
            binary = system_ffmpeg()
            if binary is not None:
                exporter = FfmpegExporter(
                    source, destination, state, "gif", muted=True, binary=binary
                )
            else:
                exporter = GifExporter(source, destination, state)
        except (OSError, ValueError) as exc:
            problem = f"Converting to GIF failed: {exc}."
        landing = _GifLanding(exporter, source, destination, elapsed, reason)
        if exporter is None:
            self._land_instead_of_gif(landing, problem)
            return
        self._gif_landings.append(landing)
        # Nothing is on disk under it until the GIF is finished.
        output._promised_paths.add(destination)
        exporter.finished.connect(partial(self._on_gif_landed, landing))
        exporter.failed.connect(partial(self._on_gif_land_failed, landing))
        exporter.start()

    def _forget_gif(self, landing: _GifLanding) -> bool:
        """Take `landing` off the list, and say whether the bar is still
        its to change: a recording started since has the bar now."""
        output._promised_paths.discard(landing.destination)
        if landing in self._gif_landings:
            self._gif_landings.remove(landing)
        return (
            self._armed_recording is None
            and self._active_recording is None
            and not self._starting_recording
        )

    def _on_gif_landed(self, landing: _GifLanding, written: str) -> None:
        """`_land_recording_as_gif`'s success path: the raw recording was
        only ever staging for the GIF, so it is discarded rather than
        landed alongside it -- landing both would defeat the point of a
        destination that skips the trip through the player.
        """
        owns_bar = self._forget_gif(landing)
        destination = Path(written)
        _remove_take(landing.source)
        setup_desktop.add_recent_capture(destination)
        self._rebuild_recent_menu()
        if landing.reason is not None:
            self._report_shortcut(f"{landing.reason} Saved to {destination}")
        else:
            self._report_shortcut(f"Recording saved to {destination}")
        if owns_bar:
            self._show_finished_bar(destination, landing.elapsed)

    def _on_gif_land_failed(self, landing: _GifLanding, why: str) -> None:
        self._land_instead_of_gif(landing, f"Converting to GIF failed: {why}.")

    def _land_instead_of_gif(self, landing: _GifLanding, why: str) -> None:
        """Save the recording itself where the GIF would have gone. It is
        the only copy there is, and a conversion that failed is no reason
        to lose it."""
        owns_bar = self._forget_gif(landing)
        said = why if landing.reason is None else f"{landing.reason} {why}"
        try:
            landed = self._land_recording(str(landing.source), "save", reason=said)
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            self._report_failed_take(
                f"{said} Saving the recording failed", exc, landing.source
            )
            if owns_bar:
                self._close_recording_bar()
            return
        if owns_bar:
            self._show_finished_bar(landed, landing.elapsed)

    def _discard_recording(self) -> None:
        """Tray action (recording.md ticket 9): stop the in-progress
        recording and throw its temp file away rather than land it -- no
        move, no clipboard, and a distinct tray message from the one
        `_land_recording` reports.

        There is nowhere else to reach this from: `RecordingBar`'s own
        docstring is deliberate that its one pill is one click target, so
        a second, distinct way to end a recording lives on the tray's
        context menu instead (see its construction comment in `__init__`).

        Guarded exactly like `_stop_recording`'s own re-entrancy check --
        a discard while a stop (or another discard) is already unwinding
        must be a no-op, not a second `backend.stop()` over the same
        in-flight recording.
        """
        if self._starting_recording:
            # Nothing exists to discard yet; remembered and honoured the
            # moment it does.
            self._pending_start_request = "discard"
            return
        if self._stopping_recording or self._active_recording is None:
            return
        self._stopping_recording = True
        self._teardown_recording_ui()
        backend, path, _after = self._active_recording
        try:
            # Not `stop()`: a recording made of pieces deletes them all
            # rather than joining them for the result to be deleted.
            backend.discard()
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            self._report_shortcut(f"Stopping the recording failed: {exc}")
        finally:
            self._active_recording = None
            self._stopping_recording = False
            self._save_before_quitting = False
            self._stop_watching_for_termination()
        try:
            Path(path).unlink(missing_ok=True)
        except OSError as exc:
            # Windows will not delete a file its recorder still has open.
            # Marked, so the startup sweep deletes it instead of recovering
            # a take the user threw away.
            try:
                Path(f"{path}{_DISCARDED_SUFFIX}").touch()
            except OSError as marker_exc:
                log.note(f"Note: {path} could not be marked discarded: {marker_exc}")
            self._report_shortcut(
                f"The discarded recording could not be removed yet ({exc}). "
                "Snipux removes it the next time it starts."
            )
            return
        self._report_shortcut("Recording discarded.")

    def _on_overlay_dismissed(self) -> None:
        """Called once, by `OverlayWindow`'s own `on_dismissed` hook, the
        moment the current overlay's session actually ends -- Copy, Save,
        Enter, or Esc, every one of which routes through `closeEvent`
        (SNX-62). Clearing `self._overlay` here, rather than leaving
        `start_capture`'s guard to re-derive "is it still open" from
        `isVisible()`, is what makes a stale overlay unable to wedge this
        guard shut for the rest of the session: whatever ends the overlay,
        this is the one path that lets the next Snip request through.

        An armed recording goes with it. The overlay is what holds the
        region while a recording is being set up, so dismissing it -- Esc,
        most often -- is the user saying they do not want this one. Leaving
        `_armed_recording` set left a bar offering to Record a region that
        was no longer on screen, and a Record button that would have filmed
        it anyway.
        """
        self._overlay = None
        if self._recording_hud is not None:
            # Whatever is behind the bar from here is the live desktop, not
            # the frame it was blurring.
            self._recording_hud.set_backdrop_host(None)
        if self._armed_recording is not None or self._countdown_timer is not None:
            self._cancel_armed_recording()


# The process's QApplication, kept alive here for as long as the process
# lives. PyQt collects a QApplication nothing holds a Python reference to,
# exactly like the parentless widgets elsewhere in this file -- and a
# collected QApplication takes the thread's event dispatcher with it, which
# is precisely the state `_ensure_qapplication` exists to avoid. A local
# variable is not enough: the one in `run_resident_app` goes out of scope
# between building the app and claiming the socket.
_QAPPLICATION: QApplication | None = None


def _ensure_qapplication() -> QApplication:
    """The process's `QApplication`, building one if there isn't one yet.

    Must be called before `Transport.try_claim()`, never after. `try_claim`
    builds a `QLocalServer` and starts it listening, and Qt gives a socket
    notifier created with no `QApplication` alive a thread with no event
    dispatcher. Constructing the `QApplication` afterwards does not adopt
    it -- it orphans it, prints "QSocketNotifier: current thread's event
    dispatcher has already been destroyed", and `newConnection` never fires
    again for the life of the process.

    That is not a cosmetic warning. It meant the resident accepted no
    forwarded requests at all, so `snipux --snip` -- and therefore the
    keyboard shortcut, its only real caller -- did nothing, silently and
    always, while the tray's own Snip item (a direct call, no socket) kept
    working and made it look like the shortcut alone was cursed.

    Reuses an existing instance rather than constructing unconditionally:
    PyQt raises on a second QApplication in one process, which is exactly
    what a test suite's shared fixture provides.
    """
    global _QAPPLICATION
    app = QApplication.instance()
    if app is None:
        platform.current.set_app_identity()
        app = QApplication(sys.argv)
    # Held module-level, not merely returned: a caller that drops the
    # returned value -- which `run_resident_app` legitimately does, having
    # no further use for it before `_become_resident` asks again -- would
    # otherwise let it be collected between here and `try_claim()`.
    _QAPPLICATION = app
    return app


# A handler that raises on every mouse move raises hundreds of times a
# second, so each distinct traceback is written once per process, and the
# file is cut back to its newest half once it passes this -- small enough to
# attach to a bug report, however long the process ran.
_CRASH_LOG_LIMIT_BYTES = 256 * 1024


def crash_log_path() -> Path:
    """Where an unhandled exception is written down: `crash.log`, beside
    `config.json`, the one folder snipux already keeps its own files in on
    every platform.
    """
    return setup_desktop.config_path().parent / "crash.log"


def install_crash_log(
    log_path: Callable[[], Path] = crash_log_path,
    notify: Callable[[str], None] | None = None,
) -> None:
    """Make an unhandled exception a logged event, not the end of the process.

    PyQt6 answers an exception escaping a Python override of a Qt virtual --
    `mouseMoveEvent`, `paintEvent`, any slot -- by calling `qFatal()`, which
    aborts, *unless* `sys.excepthook` has been replaced. A provider missing a
    method `mouseMoveEvent` called was enough to make snipux vanish the
    moment Window mode was armed, with nothing on screen and nothing on disk.
    Replacing the hook keeps the process alive; writing the traceback to
    `crash_log_path()` gives the user something to attach to a report, since
    a tray app started from a shortcut has no terminal to print to.

    Installed only by the process that becomes resident, never at import: a
    test run or a one-shot `--list-backends` has no business changing how the
    interpreter reports errors.

    `log_path` is a callable rather than a path so the location is resolved
    when an exception happens, not when the hook is installed.

    `notify`, when given, also tells the user, once per distinct failure
    (its type and the line that raised it). A
    log alone was not enough: a snip that failed to open looked exactly like
    a hotkey that had stopped working, with nothing on screen to say
    otherwise.
    """
    already_logged: set[str] = set()
    notified: set[tuple[type, str, int]] = set()

    def log_unhandled(exc_type, exc, tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        if text in already_logged:
            return
        already_logged.add(text)
        # None under pythonw and the windowless launcher, which have no
        # console to write to.
        if sys.stderr is not None:
            try:
                sys.stderr.write(text)
            except (OSError, ValueError):
                pass
        try:
            path = log_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            _trim_crash_log(path)
            stamp = datetime.datetime.now().isoformat(timespec="seconds")
            with path.open("a", encoding="utf-8") as crash_log:
                crash_log.write(f"--- {stamp} snipux {__version__}\n{text}\n")
        except OSError:
            # A log that cannot be written must not raise from the hook:
            # that would put the error back in Qt's hands.
            pass
        # One notice per failure, where a failure is its type and the line
        # that raised it: a message that changes each time (a position in a
        # paint error) would otherwise be a balloon per frame. Not the type
        # alone -- in a session lasting days the second AttributeError is
        # almost never the first one again, and it was logged and never shown.
        failure = (exc_type, *_raised_at(tb))
        if notify is not None and failure not in notified:
            notified.add(failure)
            try:
                notify(f"Something went wrong: {exc}. Details are in {log_path()}.")
            except Exception as notify_error:  # noqa: BLE001 - must not leave the hook
                # Raising here would put the error back in Qt's hands; the
                # log already has the original.
                log.note(f"Note: could not show the error notice: {notify_error}")

    sys.excepthook = log_unhandled


def _raised_at(tb) -> tuple[str, int]:
    """The file and line an exception was raised from: the innermost frame
    of its traceback, or nowhere for one that has none."""
    frames = traceback.extract_tb(tb)
    if not frames:
        return ("", 0)
    return (frames[-1].filename, frames[-1].lineno or 0)


def _trim_crash_log(path: Path) -> None:
    """Cut `path` back to its newest half once it passes the limit, starting
    at an entry boundary so the file never opens mid-traceback.
    """
    try:
        if path.stat().st_size <= _CRASH_LOG_LIMIT_BYTES:
            return
    except FileNotFoundError:
        return
    tail = path.read_bytes()[-(_CRASH_LOG_LIMIT_BYTES // 2):]
    boundary = tail.find(b"\n--- ")
    path.write_bytes(tail[boundary + 1:] if boundary != -1 else tail)


def _become_resident(
    registry: BackendRegistry,
    transport: Transport,
    start_capture_immediately: bool = False,
    open_settings_immediately: bool = False,
    open_path_immediately: Path | None = None,
    open_editor_immediately: str | None = None,
    open_history_immediately: bool = False,
) -> int:
    """Build the `QApplication`/`AppController` and run the event loop.

    Assumes `transport.try_claim()` has already returned True for
    `transport` -- calling try_claim() a second time on the same transport
    would have it probe its own not-yet-listening state and misreport
    itself as not primary, so becoming primary is always a precondition
    here rather than something this function repeats.

    Shared by `run_resident_app()` (a bare `snipux` launch), `main()`'s
    `--snip` path, its `--settings` path (SNX-78), and its `PATH` path,
    whenever nothing was resident yet: refusing to start one there made
    whether Super+Shift+S did anything at all depend on invisible state the
    user had no way to see (SNX-53), and the same would be true of a
    `--settings` launch on a machine with no tray to fall back on, or a
    `snipux PATH` run with no resident to hand it to.
    `start_capture_immediately`/`open_settings_immediately`/
    `open_path_immediately` are what tell the four callers apart -- a bare
    launch opens idle to the tray, `--snip` opens the overlay right away,
    `--settings` opens Settings right away, `PATH` opens it in its editor
    right away, and `--editor`
    (`open_editor_immediately`) opens the editor window, each the same as if
    it had forwarded its request to an instance that was already up.

    `install_hotkey_listener()` runs here, once, for the same reason: this
    is the process that is actually resident, so it is the one that should
    hold the Windows global hotkey registration (SNX-91) -- not every
    `AppController` a test happens to construct directly.

    `run_first_launch_setup()` (SNX-95) runs here too, for the identical
    reason: whether desktop integration has ever run is a real, one-time
    action against the OS (writing files, binding a shortcut), not
    something every `AppController` a test builds should also trigger.

    Called in exactly this order, not the other way around: on a genuinely
    first-ever launch, `install_hotkey_listener()` has already bound the
    real shortcut by the time `run_first_launch_setup()` runs -- so the
    shortcut works immediately, with nothing left for a restart to pick up
    later (SNX-101). `WindowsPlatform.install_desktop_integration()`
    depends on this ordering too: it says nothing about when the shortcut
    takes effect, exactly because it never runs before this already has.

    `platform.current.ensure_stable_install()` (SNX-103) runs first, ahead
    of either: a portable Windows build relocates itself to a stable
    per-user location here, on *every* launch that gets this far, not just
    a first one -- unlike `run_first_launch_setup()` just below, which
    only ever calls into desktop integration once and then stays silent
    forever after, this has to keep running so that a newer download run
    over an already-set-up older install still replaces it. It has to
    happen before `run_first_launch_setup()` reaches
    `install_desktop_integration()`, too: that is what points the Start
    Menu/Startup shortcuts at the relocated copy instead of wherever this
    process happened to be launched from. A no-op everywhere this isn't a
    portable build (see `Platform.ensure_stable_install()`'s own
    docstring), so this costs every other platform nothing.
    """
    # Already built by whoever called `try_claim()` -- see
    # `_ensure_qapplication`, which must run before the claim, not after.
    app = _ensure_qapplication()
    # First, so nothing below -- and nothing in the event loop after it --
    # can take the process down through an exception in a Qt handler. The
    # tray that tells the user does not exist yet, so it is attached below;
    # anything that fails before then is logged only.
    report: list[Callable[[str], None]] = []
    install_crash_log(notify=lambda message: report and report[0](message))

    platform.current.ensure_stable_install()

    controller = AppController(registry, transport)
    report.append(controller._report_shortcut)
    app.aboutToQuit.connect(controller._finish_recording_work)
    controller.install_hotkey_listener()
    controller.run_first_launch_setup()
    controller.recover_leftover_takes()
    # Once a day, on the launch that becomes resident -- so at most one
    # request per day however many snips are taken, and none at all on a
    # day snipux is not opened. Says nothing unless there is something to
    # say (`check_for_updates_daily`).
    controller.check_for_updates_daily()
    controller.warm_recent_thumbnails()
    # Reading the system font list is ~120ms on Windows and the first
    # overlay needs it. Once the loop is idle, so the first snip after
    # launch is not the one that pays for it.
    QTimer.singleShot(0, design.font_families)
    if start_capture_immediately:
        controller.start_capture()
    else:
        # After the fonts, and never ahead of a snip already asked for.
        QTimer.singleShot(0, controller.warm_first_snip)
    if open_settings_immediately:
        controller.open_settings()
    if open_path_immediately is not None:
        controller.open_path(open_path_immediately)
    if open_editor_immediately is not None:
        controller.open_editor(open_editor_immediately)
    if open_history_immediately:
        controller.open_history()
    return app.exec()


def _release_closed() -> None:
    """Free a closed pin, review window or player now, not whenever the
    cycle collector gets to it.

    Dropping it from the controller's list does not free it. The `closed`
    connection that got us here is a lambda holding the window, kept alive
    by the window, and the windows wire lambdas and callbacks of their own
    the same way -- so only the collector can free one, and with it the
    full-size picture or decoder it holds: 59 MB for one pinned 5K desktop.
    Left alone, the collector's full passes get rarer the longer the
    process lives, and in a session of days a closed window stayed.

    So one pass is asked for, on the next turn of the event loop -- not
    here, which is inside the window's own `closeEvent` and no place to
    delete it. Measured at 2.5 ms with ~35,000 objects alive.

    Not `deleteLater()`: once the Qt object is gone PyQt can no longer
    show the collector the window's connections, and the Python half --
    the half holding the picture -- is then never freed at all. Measured,
    and worse than what this replaces.
    """
    QTimer.singleShot(0, gc.collect)


def _present(window: QWidget) -> None:
    """Show `window` in front, with the keyboard."""
    window.show()
    window.raise_()
    window.activateWindow()
    platform.current.take_keyboard_focus(window)


def _report_delivery(delivery: Delivery) -> int:
    """Finish a request only the resident can act on, saying so in the
    terminal it was typed in when it did not."""
    if delivery is Delivery.ACKNOWLEDGED:
        return 0
    if delivery is Delivery.NO_ANSWER:
        print(handoff.BUSY_MESSAGE, file=sys.stderr)
        return 0
    if delivery is Delivery.IGNORED:
        print(
            "snipux: the Snipux that is already running is an older version and "
            "does not understand this. Quit it from the tray and start it again "
            "to finish updating.",
            file=sys.stderr,
        )
        return 1
    print("snipux: the Snipux that was running stopped. Try again.", file=sys.stderr)
    return 1


def _after_delivery(delivery: Delivery, *, path: Path | None = None) -> int:
    """Finish an editor request a resident was sent. Only a resident that
    hung up, or could not be reached, means opening the editor here: one
    that is busy has the request, and a second editor would be a duplicate.
    """
    if delivery is Delivery.ACKNOWLEDGED:
        return 0
    if delivery is Delivery.NO_ANSWER:
        print(handoff.BUSY_MESSAGE, file=sys.stderr)
        return 0
    return _open_editor_here(path=path, older=delivery is Delivery.IGNORED)


def _open_editor_here(*, path: Path | None = None, older: bool) -> int:
    """Open the editor window in this process, because the resident will not: it
    is a Snipux from before the editors (`older`), left running by an
    upgrade, which dropped the request without a word -- or it went away
    between this launch finding it and asking it.

    Here rather than only telling the user to restart, because a launcher
    that opens its window is better than one that explains why it did not
    -- and an editor needs nothing the resident owns. The window is
    standalone: when it closes this process ends, and the old resident
    keeps the tray and the shortcut until it is restarted.
    """
    if older:
        message = (
            "snipux: the Snipux that is already running is an older version, so "
            "this editor opened on its own. Quit Snipux from the tray and start "
            "it again to finish updating."
        )
    else:
        message = "snipux: could not reach the running Snipux, so this editor opened on its own."
    print(message, file=sys.stderr)
    window = EditorWindow()
    if path is not None:
        window.open_path(path)
    _present(window)
    app = QApplication.instance()
    app.setQuitOnLastWindowClosed(True)
    return app.exec()


def run_resident_app(
    registry: BackendRegistry | None = None, transport: Transport | None = None
) -> int:
    """The real, resident entry point: builds the `QApplication`, enforces
    single-instance, and runs the event loop until Quit.

    If another instance is already running, forwards a capture request to
    it instead of starting a second tray icon, and returns immediately
    without starting an event loop of its own.
    """
    if registry is None:
        registry = build_default_registry()
    if transport is None:
        transport = QLocalSocketTransport()

    # Before try_claim(), never after -- see `_ensure_qapplication`.
    _ensure_qapplication()

    if not transport.try_claim():
        transport.send_snip_request()
        return 0

    return _become_resident(registry, transport)


def cli() -> int:
    """The full CLI: what `snipux` and `python -m snipux` reach whenever
    `snipux.handoff` cannot forward their request to a running snipux, and
    what the windowed PyInstaller build runs directly.

    A `console_scripts` entry point calls `module:function()` directly, so
    it cannot execute an `if __name__ == "__main__":` block -- this
    reproduces `__main__.py`'s dispatch rule (arguments present -> the
    display-free CLI diagnostics in `main()`; none -> the resident,
    tray-icon app) as an importable function instead.

    With no arguments, `platform.current.relaunch_without_console()` gets
    the launch first (#52). On Windows this process is running inside a
    console, and closing that console would close the tray app with it, so
    it starts `snipuxw` detached and this process returns, taking the
    console with it. Anywhere there is nothing to hand off to -- Linux,
    macOS, a frozen build, a checkout, or an install whose `snipuxw` cannot
    be found -- it becomes the resident app itself, as it always has.
    """
    return _dispatch(may_relaunch=True)


def gui() -> int:
    """What `snipuxw` reaches through `snipux.handoff`: what the Windows
    Start Menu and Startup shortcuts run, and what a bare `snipux` hands off
    to (#52).

    `cli()`'s dispatch without the relaunch. This process already has no
    console for anything to close, and relaunching would only start
    another copy of itself.
    """
    return _dispatch(may_relaunch=False)


def _dispatch(*, may_relaunch: bool) -> int:
    """The body `cli()` and `gui()` share.

    `reattach_console()` (SNX-100) runs first, before anything else here
    has a chance to `print()` -- every launch path goes through this, which
    is what makes it the right place for a step that has to happen before
    anything can safely write to stdout/stderr at all.

    It only joins the parent's console when there are arguments. A command
    has output someone in that terminal is waiting to read. The resident
    app has none, runs until Quit, and a console it had attached itself to
    would take it down when closed -- #52's bug, reached from the inside
    instead of through a console-stub launcher.
    """
    arguments = sys.argv[1:]
    # Ahead of the console on purpose: see the Windows implementation.
    handed_off = platform.current.hand_off_to_stable_install(arguments)
    if handed_off is not None:
        return handed_off
    reattach_console(attach=bool(arguments))
    # Before anything starts a program: from inside a bundle they would
    # inherit its libraries and fail -- see snipux/hostenv.py.
    hostenv.install()
    try:
        if arguments:
            return main()
        if may_relaunch and platform.current.relaunch_without_console():
            return 0
        return run_resident_app()
    except ClaimError as error:
        _say_snipux_cannot_start(str(error))
        return 1


def _say_snipux_cannot_start(message: str) -> None:
    """Tell the user this launch is giving up, and why.

    On stderr for a terminal, and in a dialog as well: a launch from the
    shortcut or the app grid has no terminal, and giving up where nobody
    can see it is the failure this exists to end. The `QApplication` is
    already up -- every path builds it before `try_claim()`.
    """
    if sys.stderr is not None:
        print(message, file=sys.stderr)
    if QApplication.instance() is not None:
        QMessageBox.warning(None, "Snipux", message)
