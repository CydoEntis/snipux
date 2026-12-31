"""The system ffmpeg, run as a process and listened to."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QRect, QSize

from .... import hostenv, platform
from ....design import tokens
from ....shapes import Shape
from ...closeups.path import ViewPath
from ...trim import TrimState
from ..base import Export
from .arguments import FfmpegCommand
from .cuts import SeekedCuts
from .diagnosis import Diagnosis
from .ink import ink_layers
from ...tracks.mix import mix_graph
from ...tracks.model import Track
from ....i18n import tr


def _plausible_fps(fps: float) -> float:
    # A GNOME screencast declares `r_frame_rate=1000/1` -- a millisecond
    # timebase, not a thousand frames a second -- with no average rate
    # at all. Copied through, that made ffmpeg duplicate ~31 real frames
    # into 1,455 and stamp the output as 1000fps: a file every player
    # has to work around. Anything outside a plausible range is not a
    # frame rate, it is a timebase, and gets replaced.
    return fps if 1 <= fps <= 120 else float(tokens.PLAYER_FPS)


def _copies_video(source: Path, format_id: str, state: TrimState, *, layers, crop, views, mix) -> bool:
    """Nothing cut, and the container the recording is already in: every
    video frame the export would hold is one the file already has. Only
    then -- a copy can start and end on keyframes alone, so a trim copied
    would not land where the handles were put. In practice this is "the same
    clip without its sound", since the window writes nothing at all when the
    sound is kept too."""
    return (
        format_id in ("mp4", "webm")
        and source.suffix.lower() == f".{format_id}"
        and not state.trimmed
        and not layers
        and crop is None
        and views is None
        and mix is None
    )


class FfmpegExporter(Export):
    """Writes the trimmed range with the system ffmpeg. Never touches the source.

    Preferred over `Mp4Exporter` whenever `system_ffmpeg()` finds one, because
    it is the difference between an MP4 that plays in a browser and one
    that does not (on Linux), because it is faster than the clip plays, and
    because a re-encoded WebM is not reachable any other way. `Mp4Exporter`
    remains the fallback and is not going away:
    ffmpeg is an optional convenience, never a requirement.

    Runs as a `QProcess` rather than a blocking `subprocess`, so the window
    keeps painting and the footer can report progress -- ffmpeg's own
    `-progress pipe:1` reports `out_time_us` against the range being
    written, which is exactly the fraction wanted.

    `marks` are in the video's own pixels, of which there are `size`.
    """

    def __init__(
        self,
        source: Path,
        destination: Path,
        state: TrimState,
        format_id: str,
        *,
        muted: bool,
        binary: str,
        fps: float = tokens.PLAYER_FPS,
        marks: list[Shape] = (),
        size: QSize = QSize(),
        has_sound: bool = True,
        crop: QRect | None = None,
        views: ViewPath | None = None,
        tracks: list[Track] | None = None,
        quality: str = "balanced",
        parent: QObject | None = None,
    ):
        super().__init__(destination, parent)
        fps = _plausible_fps(fps)
        cuts = SeekedCuts.of(state, fps)
        mix = mix_graph(tracks, cuts.seek, cuts.reach) if tracks else None
        # Every track taken out: nothing to mix is no sound.
        muted = muted or (bool(tracks) and mix is None)
        layers = ink_layers(list(marks), size) if marks and format_id != "m4a" else []
        copies_video = _copies_video(
            source, format_id, state, layers=layers, crop=crop, views=views, mix=mix
        )
        self._command = FfmpegCommand(
            source, self._part, format_id, binary, fps, muted,
            cuts=cuts,
            has_sound=has_sound and not muted and format_id != "gif",
            copies_video=copies_video,
            crop=crop,
            layers=layers,
            views=views,
            graph_file=self._part.with_name(f"{self._part.stem}.graph.txt"),
            mix=mix,
            quality=quality,
        )
        self._process: QProcess | None = None
        self._diagnosis = Diagnosis()

    def arguments(self) -> list[str]:
        return self._command.arguments()

    # -- running it --------------------------------------------------------

    def start(self) -> None:
        try:
            self._write_ink()
        except OSError as exc:
            self._fail(tr("could not write {name}: {error}", name=self._destination.name, error=exc))
            return
        self._process = QProcess(self)
        hostenv.apply_to_qprocess(self._process)
        self._process.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        self._process.readyReadStandardOutput.connect(self._read_progress)
        self._process.readyReadStandardError.connect(self._read_errors)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        # Every core at full, it would have the window it was started from wait.
        self._process.started.connect(self._give_way)
        self._process.start(self._command.binary, self.arguments())

    def _give_way(self) -> None:
        platform.current.give_way(self._process.processId())

    def _write_ink(self) -> None:
        """Each layer of ink as a PNG, for ffmpeg to lay over the video.
        Beside the file being written: that folder is the one both of us can
        be sure to reach, where a sandboxed ffmpeg has a /tmp of its own."""
        pictures = [
            layer.picture for layer in self._command.layers if layer.picture is not None
        ]
        for number, picture in enumerate(pictures):
            path = self._part.with_name(f"{self._part.stem}.ink{number}.png")
            self._command.ink_files.append(path)
            if not picture.save(str(path), "PNG"):
                raise OSError(tr("{name} could not be written", name=path.name))

    def _unfinished(self) -> set[Path]:
        return {self._part, self._command.graph_file, *self._command.ink_files}

    def cancel(self) -> None:
        if self._done:
            return
        # First: killed, it reports that it finished.
        self._done = True
        if self._process is not None:
            self._process.kill()
            # So that the file is closed, and can be deleted on Windows.
            self._process.waitForFinished(2000)
        self._shut_down()

    # -- what it says --------------------------------------------------------

    def _read_progress(self) -> None:
        text = bytes(self._process.readAllStandardOutput()).decode("utf-8", "replace")
        for line in text.splitlines():
            key, _, value = line.partition("=")
            if key.strip() != "out_time_us":
                continue
            try:
                written = int(value) / 1_000_000
            except ValueError:
                continue
            fraction = written / self._command.cuts.duration
            self.progressed.emit(max(0.0, min(1.0, fraction)))

    def _read_errors(self) -> None:
        text = bytes(self._process.readAllStandardError()).decode("utf-8", "replace")
        self._diagnosis.read(text)

    def _on_error(self, error) -> None:
        # Only a start that failed: a crash is followed by `finished`, which
        # reports it, and reporting it twice failed the export after it too.
        if error == QProcess.ProcessError.FailedToStart:
            self._fail(tr("ffmpeg could not be started"))

    def _on_finished(self, code: int, status) -> None:
        if self._done:
            return
        crashed = status == QProcess.ExitStatus.CrashExit
        if not crashed and code == 0 and self._part.exists() and self._part.stat().st_size:
            self._announce(self._part)
            return
        self._fail(self._diagnosis.reason(
            tr("ffmpeg stopped unexpectedly") if crashed
            else tr("ffmpeg exited with {code}", code=code)
        ))
