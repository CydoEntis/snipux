"""What an OS can capture, record and read, and why not where it cannot."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QCursor

from snipux.i18n import tr

from .inputwatch import InputWatch
from .sound import SoundLost, SoundSource

if TYPE_CHECKING:
    from snipux.capture import BackendRegistry
    from snipux.recording import RecorderRegistry


class Capabilities(ABC):
    """The registries of backends this OS can try, and whether each thing
    the chrome offers works here."""

    # Whether Qt's own recorder writes H.264 here, with no system ffmpeg.
    qt_encodes_h264 = False

    @abstractmethod
    def build_capture_registry(self) -> "BackendRegistry":
        """The `capture.BackendRegistry` this platform can capture with.

        What `app.build_default_registry()` asks for instead of branching
        on `capture.detect_session_type()` itself (SNX-86) -- so a platform
        with no session-type concept at all (Windows, macOS) has a real
        answer instead of no branch matching. A platform with nothing
        implemented yet must still return a registry that says so -- see
        `capture.UnsupportedPlatformBackend` -- rather than an empty one or
        a raised exception, since `--list-backends` has to work everywhere.
        """

    @abstractmethod
    def build_recording_registry(self) -> "RecorderRegistry":
        """The `recording.RecorderRegistry` this platform can record with
        (SNX-119) -- what a caller asks for instead of branching on
        `sys.platform` itself, the same seam `build_capture_registry()`
        already is for capture.

        Unlike `build_capture_registry()`, a platform with nothing
        implemented yet raises `UnimplementedPlatformError` here rather
        than handing back a registry containing a placeholder backend:
        recording has no `--list-backends`-style caller yet that needs a
        real answer on every platform, and `recording` has no
        `UnsupportedPlatformBackend` of its own to construct one from.
        """

    def records_audio(self) -> bool:
        """Whether this platform's recorder can capture an audio track.

        Chrome only, like `reserved_top`: it decides whether the recording
        bar's audio control is offered live or inert, never what the
        recorder actually does. The recorder's own backend is still the
        thing that would carry audio if there were any.

        Defaults to True because a recorder that cannot do audio is the
        exception rather than the rule -- `QMediaRecorder` on Windows takes
        a source and records one. Linux overrides it: the whole Wayland
        route is `org.gnome.Shell.Screencast`, which has no audio option to
        pass, so there is nothing a control could be wired to.

        Answered here rather than by a `sys.platform` test at the bar,
        because this is the one place that question is allowed to be asked
        (CLAUDE.md), and because "can this machine record audio" is exactly
        the shape of thing that will differ again on macOS.
        """
        return True

    def audio_unavailable_reason(self) -> str:
        """Why `records_audio()` is False, for the control to carry.

        The handoff's rule is that an option which cannot work is shown
        with its reason rather than hidden -- hiding it is the same lie
        told quietly, and a user who cannot see why has no way to tell a
        missing feature from a broken one. Empty when audio *is* available,
        since there is nothing to explain.
        """
        return ""

    def audio_source_unavailable_reason(self, source: str) -> str:
        """Why the recording bar's audio `source` ("system", "mic" or
        "off", `design.tokens.AUDIO_SOURCES`) cannot be chosen here, or ""
        when it can.

        Per source because `records_audio()` is one answer for all of them,
        and Windows has two: whether there is a microphone, and whether there
        is anything to play sound through. "off" is always available -- a recording
        with no audio track is something every recorder can make.
        """
        if source == "off" or self.records_audio():
            return ""
        return self.audio_unavailable_reason()

    def open_computer_sound(self) -> SoundSource:
        """Listen to what the computer is playing, on the calling thread.

        Only where a recorder takes sound from here rather than recording
        it itself: Windows. Raises `SoundLost` when nothing can be opened.
        """
        raise SoundLost("not supported on this platform")

    def open_microphone(self, device_id: str) -> SoundSource:
        """Listen to the microphone `device_id` names, or the default one for
        "", on the calling thread -- where a recorder mixes it with the
        computer's sound itself: Windows. Raises `SoundLost` likewise."""
        raise SoundLost("not supported on this platform")

    def watch_input(self) -> InputWatch | None:
        """Start seeing clicks and shortcuts in every program, or None where
        that cannot be done, which `input_watch_unavailable_reason` says why
        of. Whoever asked closes it."""
        return None

    def input_watch_unavailable_reason(self) -> str:
        """Why `watch_input` would answer None; empty where it would not."""
        return tr("Not possible on this system")

    def pointer_position(self) -> QPoint:
        """Where the pointer is, logical and virtual-desktop."""
        return QCursor.pos()

    def show_pin(self, widget, rect: QRect) -> None:
        """Show a pin at `rect` (logical, virtual-desktop). Its own geometry
        and flags are enough, except where the compositor has to be asked."""
        widget.show()

    def can_pin(self) -> bool:
        """Whether a pin (SNX-83) can be placed at the selection's exact
        rect and kept on top here.

        Chrome only, like `exclude_from_capture` and `records_audio`: it
        decides whether Pin is offered live on the destination menu or
        greyed with `pin_unavailable_reason()`, never anything about the
        window itself once one is allowed to open.

        Defaults to False. A pin needs two things a client can only ask the
        compositor for on some platforms: placing its own window at a given
        screen rect, and asking to stay on top of everything else. Windows
        answers True for both; Linux answers True under X11 and False under
        Wayland, where neither is available to a client at all -- see
        `LinuxPlatform.can_pin`.
        """
        return False

    def pin_unavailable_reason(self) -> str:
        """Why `can_pin()` is False, for the greyed destination-menu row to
        carry -- the handoff's rule that an option which cannot work says
        why, the same as `audio_unavailable_reason()` and
        `text_recognition_unavailable_reason()`. Empty when pinning is
        available.
        """
        return tr("Not supported on this platform yet")

    def records_cursor(self) -> bool:
        """Whether a recording here can be asked to include or leave out the
        mouse pointer.

        Chrome only, like `can_pin` and `records_audio`: it decides whether
        the chooser row offers the toggle live or greyed with
        `cursor_toggle_unavailable_reason()`, never what the recorder then
        does with the answer.

        Defaults to False, so a platform that has not thought about it does
        not offer a control that silently does nothing -- which is exactly
        what Settings did before this existed: a switch that read as
        universal and only ever reached GNOME.
        """
        return False

    def prepare_recording(self) -> None:
        """Begin finding out, in the background, what this computer records
        with, so the first recording need not wait for it. Returns at once;
        nothing to find out by default."""

    def recording_extension(self) -> str:
        """The kind of file a recording is saved as here, without the dot."""
        return "mp4"

    def cursor_toggle_unavailable_reason(self) -> str:
        """Why `records_cursor()` is False, for the greyed control to carry
        -- the same rule as `pin_unavailable_reason()`: an option that
        cannot work says why, because a user who cannot see the reason has
        no way to tell a limit from a bug. Empty where it is available.
        """
        return tr("Not supported on this platform yet")

    def follows_scrolling(self) -> bool:
        """Whether a scrolling screenshot can be taken here: the region
        grabbed again and again without anyone noticing, with a bar to end
        it that stays out of the picture.

        Chrome only, like `can_pin`: whether the chooser's Scroll is live or
        greyed with `scrolling_unavailable_reason()`. Defaults to False.
        """
        return False

    def scrolling_unavailable_reason(self) -> str:
        """Why `follows_scrolling()` is False, for the greyed row to carry.
        Empty when it is available."""
        return tr("Not supported on this platform yet")

    def recognizes_text(self) -> bool:
        """Whether `recognize_text` can read text out of an image here.

        Decides whether automatic hiding of sensitive text is offered live
        or greyed with `text_recognition_unavailable_reason()`. Defaults to
        False: a platform that has no engine to ask should say so rather
        than silently hide nothing. Windows ships one; Linux answers for
        whether a system `tesseract` is installed.
        """
        return False

    def text_recognition_unavailable_reason(self) -> str:
        """Why `recognizes_text()` is False, for the greyed control to
        carry. Empty when recognition is available."""
        return tr("Not supported on this platform yet")

    def recognize_text(self, image) -> list:
        """The words in `image` (a `QImage`), as a list of lines, each a
        list of `sensitive.RecognizedWord` with rects in `image`'s own
        pixels.

        No lines means the picture was read and holds no words. A
        recognition that could not be carried out raises
        `sensitive.RecognitionFailed` instead, so the caller cannot take
        "nothing was checked" for "nothing to hide". A platform with no
        recognition at all (`recognizes_text()` False) returns no lines.
        """
        return []
