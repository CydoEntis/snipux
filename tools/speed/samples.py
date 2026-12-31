"""Something to open: a picture and a short recording."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtMultimedia import (
    QMediaCaptureSession, QMediaFormat, QMediaRecorder, QVideoFrame, QVideoFrameInput,
)

from .watching import spin, until

_SIZE = QSize(1280, 720)
_FRAMES, _FRAME_MS = 45, 40


def picture(said: str = "Quarterly report", step: int = 0) -> QImage:
    image = QImage(_SIZE, QImage.Format.Format_ARGB32)
    image.fill(QColor("#eef1f5"))
    painter = QPainter(image)
    font = QFont()
    font.setPixelSize(48)
    painter.setFont(font)
    painter.setPen(QColor("#1b1f24"))
    painter.drawText(image.rect().adjusted(70, 60, 0, 0), Qt.AlignmentFlag.AlignTop, said)
    for bar in range(6):
        colour = QColor.fromHsv(bar * 55 % 360, 120, 215)
        painter.fillRect(70, 170 + bar * 82, 240 + (bar * 170 + step * 12) % 820, 46, colour)
    painter.end()
    return image


def recording(path: Path) -> Path | None:
    """A second or two of it moving, or None where this Qt cannot write one."""
    session, frames, recorder = QMediaCaptureSession(), QVideoFrameInput(), QMediaRecorder()
    session.setVideoFrameInput(frames)
    session.setRecorder(recorder)
    recorder.setMediaFormat(QMediaFormat(QMediaFormat.FileFormat.WebM))
    recorder.setOutputLocation(QUrl.fromLocalFile(str(path)))
    recorder.record()
    for step in range(_FRAMES):
        frame = QVideoFrame(picture("Recording", step))
        frame.setStartTime(step * _FRAME_MS * 1000)
        frame.setEndTime((step + 1) * _FRAME_MS * 1000)
        if until(lambda: frames.sendVideoFrame(frame), 1000) is None:
            break
        spin(_FRAME_MS // 4)
    recorder.stop()
    until(lambda: recorder.recorderState() is QMediaRecorder.RecorderState.StoppedState, 5000)
    return path if path.is_file() and path.stat().st_size else None
