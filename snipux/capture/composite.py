"""One frame made of every screen's own image."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage, QPainter

from . import screens
from .frame import Frame


def grab_all_screens(ratio: float) -> Frame:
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
    virtual_rect = screens.virtual_desktop_geometry()
    origin = virtual_rect.topLeft()

    image = _canvas(virtual_rect, ratio)
    painter = QPainter(image)
    for screen in screens.all_screens():
        pixmap = screen.grabWindow(0)
        if pixmap.isNull():
            painter.end()
            raise RuntimeError("qt-native: grabWindow returned an empty image for a screen")
        target = _placed(QRectF(screen.geometry()), origin, ratio)
        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
    # Closed before Frame() is constructed below, never left open across a
    # read of the image it painted, per CLAUDE.md.
    painter.end()

    return Frame(image=image, logical_origin=origin, logical_size=virtual_rect.size())


def frame_from_screen_images(shots: "list[tuple[QRectF, QImage]]") -> Frame:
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
    union, ratio = _union_and_densest_ratio(shots)
    origin = union.topLeft()

    composite = _canvas(union, ratio)
    painter = QPainter(composite)
    # Smooth: the lower-density screens are upscaled into this image, and a
    # nearest-neighbour 1.5x leaves every other row and column doubled.
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    for logical_rect, image in shots:
        painter.drawImage(
            _placed(logical_rect, origin, ratio), image, QRectF(image.rect())
        )
    # Closed before the Frame is built, per CLAUDE.md.
    painter.end()

    return Frame(
        image=composite,
        logical_origin=origin,
        logical_size=union.size(),
        screen_frames=tuple(_native_frame(rect, image) for rect, image in shots),
    )


def _union_and_densest_ratio(shots: "list[tuple[QRectF, QImage]]") -> tuple[QRectF, float]:
    union = QRectF()
    ratio = 1.0
    for logical_rect, image in shots:
        union = logical_rect if union.isEmpty() else union.united(logical_rect)
        ratio = max(
            ratio,
            image.width() / logical_rect.width(),
            image.height() / logical_rect.height(),
        )
    return union, ratio


def _canvas(logical_rect: QRectF, ratio: float) -> QImage:
    """A black image covering `logical_rect` at `ratio` pixels per logical one."""
    image = QImage(
        round(logical_rect.width() * ratio),
        round(logical_rect.height() * ratio),
        QImage.Format.Format_RGB32,
    )
    image.fill(0)
    return image


def _placed(logical_rect: QRectF, origin: QPointF, ratio: float) -> QRectF:
    """Where `logical_rect` goes, in pixels, on a canvas starting at `origin`."""
    return QRectF(
        (logical_rect.x() - origin.x()) * ratio,
        (logical_rect.y() - origin.y()) * ratio,
        logical_rect.width() * ratio,
        logical_rect.height() * ratio,
    )


def _native_frame(logical_rect: QRectF, image: QImage) -> Frame:
    """One screen's own grab, at its native resolution, as a `Frame`."""
    native = image.convertToFormat(QImage.Format.Format_RGB32)
    # 1.0 like every other Frame image: the scale lives in the ratio of
    # pixels to `logical_size`, never in a QImage's own devicePixelRatio,
    # which `grabWindow` sets to the screen's.
    native.setDevicePixelRatio(1.0)
    return Frame(
        image=native,
        logical_origin=logical_rect.topLeft(),
        logical_size=logical_rect.size(),
    )
