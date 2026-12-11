"""Where a scrolled picture goes: what any other snip would do next."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSizeF
from PySide6.QtGui import QImage

from snipux import log, output, platform, setup_desktop
from snipux.app.notices import Notices
from snipux.app.scrolling import messages
from snipux.app.snip.captured import CapturedSnips
from snipux.capture import Frame
from snipux.scrolling import ScrollRequest


class ScrollDelivery:
    def __init__(self, captured: CapturedSnips, notices: Notices):
        self._captured = captured
        self._notices = notices

    def deliver(self, picture: QImage, request: ScrollRequest) -> None:
        """Once its sensitive text is hidden, where that was asked for:
        nothing leaves before."""
        if not request.hide_sensitive:
            self._finish(picture, request)
            return
        from snipux.app.scrolling import hiding

        self._notices.say(messages.CHECKING)

        def answered(rects: list[QRectF] | None, reason: str | None) -> None:
            self._finish_read(picture, request, rects, reason)

        hiding.read(
            picture, _ratio(picture, request), platform.current.recognize_text, answered
        )

    def _finish_read(
        self,
        picture: QImage,
        request: ScrollRequest,
        rects: list[QRectF] | None,
        reason: str | None,
    ) -> None:
        if rects is None:
            log.note(f"Note: a scrolled picture could not be checked: {reason}")
            self._notices.warn(messages.NOT_CHECKED.format(reason=reason))
            self._captured.open_unsaved(picture)
            return
        self._finish(picture, request, rects)

    def _finish(
        self, picture: QImage, request: ScrollRequest, hidden: list[QRectF] | None = None
    ) -> None:
        image = _finished(picture, request, hidden or [])
        if request.outcome == "edit":
            self._captured.open_unsaved(image)
        elif request.outcome == "instant" and not setup_desktop.load_instant_saves():
            output.copy_image_to_clipboard(image)
            self._captured.on_captured(image, None, outcome=request.outcome)
        else:
            self._save(image, request.outcome)

    def _save(self, image: QImage, outcome: str) -> None:
        copies = outcome != "review" and setup_desktop.load_copy_on_save()

        def report(path: Path | None, error: OSError | None) -> None:
            if error is not None:
                output.copy_image_to_clipboard(image)
            self._captured.on_captured(
                image,
                None if error is not None else path,
                outcome=outcome,
                save_error=None if error is None else str(error),
                **({"copied": True} if copies and error is None else {}),
            )

        try:
            path = output.save_image_later(
                image, setup_desktop.load_save_folder(), on_written=report
            )
        except OSError as exc:
            report(None, exc)
        else:
            if copies:
                output.copy_image_to_clipboard(image, saved_as=path)


def _ratio(picture: QImage, request: ScrollRequest) -> float:
    """Physical pixels of the picture to a logical one of the region."""
    width = request.region.width()
    return picture.width() / width if width > 0 else 1.0


def _finished(picture: QImage, request: ScrollRequest, hidden: list[QRectF]) -> QImage:
    """`picture` with its boxes and its watermark, both in logical pixels
    from its top left corner."""
    if not hidden and request.watermark is None:
        return picture
    from snipux.overlay.sensitivecheck import solid_box
    from snipux.shapes import render_selection

    frame = Frame(
        image=picture,
        logical_origin=QPointF(0, 0),
        logical_size=QSizeF(picture.size()) / _ratio(picture, request),
    )
    whole = QRectF(frame.logical_origin, frame.logical_size)
    boxes = [solid_box(rect) for rect in hidden]
    return render_selection(frame, boxes, whole, watermark=request.watermark)
