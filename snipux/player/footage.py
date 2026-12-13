"""What is needed of a recording before it is cut with no window open: how
long it is, its frame rate and size, and whether it has sound -- what the
recording editor reads off its player as a file opens, read the same way.
`snipux mcp`'s cutting tools and instant replay both read it."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEventLoop, QSize, QTimer, QUrl

from snipux.design import tokens

# A file Qt cannot make sense of says so at once; this only bounds one it
# hangs on.
_LOADING_SECONDS = 30


@dataclass(frozen=True)
class Footage:
    duration: float  # seconds
    fps: float
    size: QSize  # its own pixels
    has_sound: bool


def read_footage(path: Path) -> Footage:
    """`path`'s facts, from a player of its own with no window and no sound."""
    from PySide6.QtMultimedia import QMediaMetaData, QMediaPlayer

    player = QMediaPlayer()
    try:
        _load(player, path)
        duration = player.duration() / 1000
        if duration <= 0 or not player.videoTracks():
            raise ValueError(f"{path.name} is not a recording Snipux can read.")
        metadata = player.metaData()
        size = metadata.value(QMediaMetaData.Key.Resolution)
        rate = metadata.value(QMediaMetaData.Key.VideoFrameRate)
        return Footage(
            duration,
            # The editor's own bounds on a rate worth believing.
            float(rate) if isinstance(rate, (int, float)) and 1 <= rate <= 120
            else float(tokens.PLAYER_FPS),
            size if isinstance(size, QSize) else QSize(),
            bool(player.audioTracks()),
        )
    finally:
        player.setSource(QUrl())
        player.deleteLater()


def _load(player, path: Path) -> None:
    """Until the player has read `path`, or found it cannot."""
    from PySide6.QtMultimedia import QMediaPlayer

    done = (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.InvalidMedia)
    loop = QEventLoop()
    deadline = QTimer()
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)
    player.mediaStatusChanged.connect(lambda status: status in done and loop.quit())
    player.errorOccurred.connect(lambda *_error: loop.quit())
    player.setSource(QUrl.fromLocalFile(str(path)))
    deadline.start(_LOADING_SECONDS * 1000)
    if player.mediaStatus() not in done and player.error() == QMediaPlayer.Error.NoError:
        loop.exec()
    deadline.stop()
