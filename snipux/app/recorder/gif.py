"""Landing a recording as a GIF: converting it instead of moving it."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from snipux import output, setup_desktop
from snipux.app.recents.saves import RecentSaves
from snipux.app.recorder import takes
from snipux.app.recorder.finished import FinishedBar
from snipux.app.recorder.landing import RecordingLander
from snipux.app.recorder.state import RecordingState
from snipux.i18n import tr

if TYPE_CHECKING:
    from snipux.player import FfmpegExporter, GifExporter

# There is no ground-truth duration for the file being converted -- getting
# one would mean decoding the recording first, the way the player does with a
# live `QMediaPlayer`, just to throw the number away a moment later.
# `FfmpegExporter`'s `-t` only ever caps the output; ffmpeg stops at end of
# input regardless, so a cap well past any plausible recording is exactly as
# correct as the real duration would have been.
_DURATION_CAP_S = 6 * 60 * 60.0


@dataclass
class _GifLanding:
    """One recording on its way to being a GIF, and what is left to say
    when it is. `source` is the only copy of the recording until then."""

    exporter: FfmpegExporter | GifExporter | None
    source: Path
    destination: Path | None
    elapsed: str
    reason: str | None


class GifLander:
    """Conversions under way. More than one, because nothing stops a second
    recording while the first is still being converted; held, because a Qt
    parent keeps the C++ side alive but not the Python wrapper carrying the
    signal connections."""

    def __init__(
        self,
        state: RecordingState,
        lander: RecordingLander,
        saves: RecentSaves,
        finished: FinishedBar,
    ):
        self._state = state
        self._lander = lander
        self._saves = saves
        self._finished = finished
        self._landings: list[_GifLanding] = []

    @property
    def is_converting(self) -> bool:
        return bool(self._landings)

    def land(self, source: Path, elapsed: str, *, reason: str | None) -> None:
        """Convert through the player's own exporters rather than a second
        ffmpeg invocation, so what one gains the other does. `GifExporter`
        where there is no system ffmpeg, so this always has an encoder.

        Asynchronous, unlike every other destination: encoding even a short
        clip is seconds, not milliseconds. A conversion that cannot start
        falls back to landing the plain recording rather than losing it.
        """
        destination = exporter = None
        problem = ""
        try:
            destination = takes.unused_recording_path(
                setup_desktop.load_recording_folder(), "gif"
            )
            exporter = _exporter_for(source, destination)
        except (OSError, ValueError) as exc:
            problem = tr("Converting to GIF failed: {error}.", error=exc)
        landing = _GifLanding(exporter, source, destination, elapsed, reason)
        if exporter is None:
            self._land_instead(landing, problem)
            return
        self._landings.append(landing)
        # Nothing is on disk under it until the GIF is finished.
        output._promised_paths.add(destination)
        exporter.finished.connect(partial(self._on_landed, landing))
        exporter.failed.connect(partial(self._on_failed, landing))
        exporter.start()

    def save_as_video(self, why: str) -> None:
        """Give up on every conversion under way and save the recordings."""
        for landing in list(self._landings):
            landing.exporter.cancel()
            self._land_instead(landing, why)

    def _forget(self, landing: _GifLanding) -> bool:
        """Take `landing` off the list, and say whether the bar is still
        its to change: a recording started since has the bar now."""
        output._promised_paths.discard(landing.destination)
        if landing in self._landings:
            self._landings.remove(landing)
        return not self._state.wants_the_bar

    def _on_landed(self, landing: _GifLanding, written: str) -> None:
        """The raw recording was only ever staging for the GIF, so it is
        discarded rather than landed alongside it."""
        owns_bar = self._forget(landing)
        destination = Path(written)
        takes.remove_take(landing.source)
        self._saves.add(destination)
        self._lander.say_saved(destination, landing.reason)
        if owns_bar:
            self._finished.show(destination, landing.elapsed)

    def _on_failed(self, landing: _GifLanding, why: str) -> None:
        self._land_instead(landing, tr("Converting to GIF failed: {error}.", error=why))

    def _land_instead(self, landing: _GifLanding, why: str) -> None:
        """Save the recording itself where the GIF would have gone. It is
        the only copy there is, and a conversion that failed is no reason
        to lose it."""
        owns_bar = self._forget(landing)
        said = why if landing.reason is None else f"{landing.reason} {why}"
        try:
            landed = self._lander.land(str(landing.source), "save", reason=said)
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            self._lander.report_failed(
                f"{said} " + tr("Saving the recording failed"), exc, landing.source
            )
            if owns_bar:
                self._finished.close()
            return
        if owns_bar:
            self._finished.show(landed, landing.elapsed)


def _exporter_for(source: Path, destination: Path) -> FfmpegExporter | GifExporter:
    from snipux.player import FfmpegExporter, GifExporter, TrimState, system_ffmpeg

    state = TrimState(duration=_DURATION_CAP_S, start=0.0, end=_DURATION_CAP_S)
    binary = system_ffmpeg()
    if binary is not None:
        return FfmpegExporter(
            source, destination, state, "gif", muted=True, binary=binary
        )
    return GifExporter(source, destination, state)
