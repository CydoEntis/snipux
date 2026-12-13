"""What a recording backend is."""

from __future__ import annotations

from abc import ABC, abstractmethod

from PySide6.QtCore import QRectF

from snipux.i18n import tr

from .options import AUDIO_BOTH, AUDIO_MIC, AUDIO_OFF, RecordingOptions


class RecordingBackend(ABC):
    """A way of recording a region of the virtual desktop on a particular
    session type."""

    # What the next `start()` records with. Set through `set_options()`
    # for the same reason `audio_source` below is set rather than passed:
    # `start()` keeps its two arguments, and a backend with no use for an
    # option never reads it.
    options: RecordingOptions = RecordingOptions()

    def set_options(self, options: RecordingOptions) -> None:
        self.options = options

    # Which of the bar's audio sources the next `start()` should record.
    # Set through `set_audio_source()` rather than a `start()` argument, so
    # a backend with no audio route at all (GNOME's screencast) keeps the
    # two-argument `start()` it already has and simply never reads this.
    audio_source: str = AUDIO_OFF

    # The kind of file this one writes, for Settings to say before there is
    # a recording to look at.
    extension: str = "mp4"

    # Whether it can record the microphone and the computer's sound at once.
    mixes_sound: bool = False

    # Whether `rect=None` records every monitor, rather than one of them.
    records_whole_desktop: bool = True

    # Whether it acts on `RecordingOptions.video_size` and
    # `video_bitrate_kbps`; one that does not picks its own.
    takes_size_and_bitrate: bool = False

    def set_audio_source(self, source: str) -> None:
        # A recorder that takes one source gets the microphone: a voice
        # left out cannot be added afterwards.
        if source == AUDIO_BOTH and not self.mixes_sound:
            source = AUDIO_MIC
        self.audio_source = source

    @abstractmethod
    def name(self) -> str:
        """A short, human-readable identifier, e.g. 'gnome-screencast'."""

    @abstractmethod
    def is_available(self) -> bool:
        """Whether this backend can plausibly run in the current session."""

    def unavailable_reason(self) -> str | None:
        """Why `is_available()` is False, or None if it is True.

        Kept as a separate accessor rather than folded into
        `is_available()` so `RecorderRegistry.available()`'s filter stays a
        plain boolean check -- same reason `CaptureBackend` keeps it
        separate.
        """
        return None

    # Whether `start()` may be called from a worker thread. Off by default,
    # and deliberately opt-in: a backend built out of QObjects cannot, since
    # a QMediaRecorder created on one thread refuses everything from
    # another -- "Operation not permitted", the same wall the player's
    # exporter hit. Only a backend whose start() touches nothing but a
    # socket may say True.
    #
    # `app.AppController` runs the start off the UI thread when every
    # available backend allows it, because GNOME's ScreencastArea blocks
    # for ~500ms and froze the window for all of it. That is a measured fix
    # for one backend, not a property to assume of the next one.
    starts_off_thread: bool = False

    @abstractmethod
    def start(self, rect: QRectF | None, path: str) -> str:
        """Begin recording to `path`: `rect` (absolute logical coordinates)
        if given, or the whole virtual desktop when `rect` is None.

        Returns the path actually written, which is not always `path`: on
        GNOME, Shell picks the container and renames to suit it, so `path`
        is a request and the return value is the answer. Callers must keep
        what comes back -- it is the only file that will exist when
        `stop()` returns.
        """

    # Whether `stop()` can take long enough to freeze the window, and is
    # safe to call from a worker thread so it need not. Opt-in for the same
    # reason `starts_off_thread` is: the Windows recorder is QObjects that
    # belong to the UI thread, and its stop is tens of milliseconds anyway.
    # `app.AppController` asks the backend that is actually recording, and
    # keeps the bar on "Saving…" with the event loop alive until it returns.
    stops_off_thread: bool = False

    @abstractmethod
    def stop(self) -> None:
        """End a recording started by this backend's `start()`."""

    # Whether this backend can pause a running recording and resume it
    # later into the same file, the paused time simply absent rather than a
    # frozen still stretched over it. Off by default, the same shape
    # `starts_off_thread` already takes for a capability a new platform
    # must not claim silently -- `RecordingBar` greys its Pause control,
    # with `pause_unavailable_reason()` below, wherever this is False.
    # `GnomeScreencastBackend` leaves it at the default:
    # `org.gnome.Shell.Screencast` has no pause call at all, so Linux pause
    # is pieces recorded separately and joined with the system ffmpeg on
    # stop (#93), not this.
    can_pause: bool = False

    def is_running(self) -> bool:
        """False once a recording that was started has ended by itself --
        its recorder crashed, or was killed. True otherwise, including
        before `start()`: only a backend that can tell says no.

        Asked on every tick of a recording, so it must not block.
        """
        return True

    def take_warning(self) -> str | None:
        """Something the user should be told about a recording that is still
        worth having -- its sound failed, say -- or None. Said once: the
        next call is about the next thing.

        Asked on every tick and after `stop()`, so it must not block.
        """
        return None

    def pause_unavailable_reason(self) -> str | None:
        """Why `can_pause` is False, for the bar's greyed Pause control to
        carry -- the same "an option that cannot work says why" rule
        `Platform.audio_unavailable_reason()` already follows. None when
        `can_pause` is True, since there is nothing to explain.
        """
        if self.can_pause:
            return None
        return tr("{recorder} cannot pause a recording", recorder=self.name())

    def pause(self) -> bool:
        """Pause the recording in progress and report whether it actually
        did -- checked rather than assumed because Qt's own `pause()` is
        allowed to do nothing where a backend beneath it cannot pause it.

        Only ever called when `can_pause` is True: a backend that declares
        it cannot pause has no reason to override this, so the default
        just says so.
        """
        raise NotImplementedError(f"{self.name()} cannot pause a recording")

    def resume(self) -> None:
        """Resume a recording paused by this backend's `pause()`; see its
        docstring."""
        raise NotImplementedError(f"{self.name()} cannot resume a recording")

    def discard(self) -> None:
        """End the recording to throw it away.

        By default just `stop()`, leaving the caller to delete the one file.
        A backend that writes more than one overrides it to delete them all,
        rather than join pieces only for the result to be deleted -- and so
        a join that fails cannot leave pieces of a discarded take behind.
        """
        self.stop()


class RecordingPartsError(RuntimeError):
    """`stop()` could not join a recording's pieces into one file.

    Carries every piece, in order, each a playable recording of its own, so
    the caller can keep them: a recording is never lost to a failed join.
    `sound` is what was recorded beside them, where there was any.
    """

    def __init__(self, message: str, parts: list[str], sound: list[str] | None = None):
        super().__init__(message)
        self.parts = list(parts)
        self.sound = list(sound or [])
