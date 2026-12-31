"""The app's icon, and the one that says it is recording."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

from snipux import design
from snipux.design import tokens
from snipux.design.mark import render_mark

# design.PACKAGE_DIR (SNX-96) rather than a second Path(__file__)-based
# guess: it already knows the difference between a source checkout/pip
# install and a PyInstaller bundle, and this logo ships inside the bundle
# the same way the rest of design/ does.
_LOGO_DIR = design.PACKAGE_DIR / "design" / "logo"
# The files are in this accent.
_OF_THE_FILES = tokens.Color.ACCENT
# What a tray, a title bar, a taskbar and Alt+Tab ask for.
_SIZES = (16, 24, 32, 48, 64, 128)


def app_icon() -> QIcon:
    """The icon in the accent the user has chosen."""
    accent = tokens.Color.ACCENT
    if accent == _OF_THE_FILES:
        return load_app_icon()
    icon = QIcon()
    for size in _SIZES:
        icon.addPixmap(QPixmap.fromImage(render_mark(size, QColor(accent))))
    return icon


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


def build_recording_icon(icon: QIcon) -> QIcon:
    """Derive the "recording" tray icon from the idle one: the same
    artwork with a filled dot painted over it, in
    `design.tokens.Color.DANGER_SOLID` -- the same red `overlay`'s own
    "Clear ink" button already uses for its danger/alert state (there as
    the translucent `DANGER_BG`; this dot needs it opaque, hence the
    sibling token -- see `DANGER_SOLID`'s own comment in tokens.py), rather
    than inventing a new colour.

    Built once, by `TrayIcon`, and swapped for the idle icon
    whenever a recording starts/stops -- not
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


def build_replay_icon(icon: QIcon) -> QIcon:
    """The icon while Instant replay keeps the screen: a ring where a
    recording has its dot -- the same red, so it reads as "the screen is
    being recorded", and hollow, so it is not mistaken for a recording the
    user started."""
    pixmap = QPixmap(icon.pixmap(_TRAY_ICON_PIXMAP_SIZE, _TRAY_ICON_PIXMAP_SIZE))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    ring = max(2.0, pixmap.width() * 0.09)
    painter.setPen(QPen(design.color("DANGER_SOLID"), ring))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    diameter = pixmap.width() * 0.42
    inset = ring / 2
    painter.drawEllipse(QRectF(
        pixmap.width() - diameter + inset, pixmap.height() - diameter + inset,
        diameter - ring, diameter - ring,
    ))
    # Closed before the QIcon reads it, as above.
    painter.end()
    return QIcon(pixmap)
