"""What the export menu offers, and what it would come to."""

from __future__ import annotations

from ...design import tokens
from .systemffmpeg import system_ffmpeg
from ...i18n import tr

# What cannot be written without a system ffmpeg, measured rather than
# assumed: `QMediaFormat` reports encoders the bundled FFmpeg (LGPL) does not
# have, and for VP8 and VP9 it has none at all. So a WebM that has to be
# encoded stays in the menu, disabled, saying why. A missing row reads as a
# bug; a greyed row with a reason reads as a limit. GIF is `gif`'s.
EXPORT_UNAVAILABLE = {
    "webm": tr("Needs ffmpeg to re-encode"),   # only when trimmed; see below
}

SUFFIXES = {"frame": ".png", "mp4": ".mp4", "webm": ".webm", "gif": ".gif", "m4a": ".m4a"}


def export_availability(
    trimmed: bool, *, ffmpeg: bool | None = None, webm_needs_encoding: bool | None = None
) -> dict[str, str]:
    """Format id -> why it is unavailable. Absent means available.

    With a system ffmpeg every format the design offers is reachable, so
    the answer is "nothing is unavailable" and the menu is the one the
    handoff drew.

    Without one, WebM is the interesting case: untrimmed it is a straight
    copy of what was recorded, which always works and needs no encoder at
    all, and trimmed it would need one Qt does not carry. So its
    availability depends on the trim, which is exactly what the handoff's
    own note ("no re-encode when untrimmed") is describing.

    `webm_needs_encoding` is that same question asked properly. A trim is
    one reason a WebM has to be encoded; a recording that is not a WebM to
    begin with (gpu-screen-recorder writes MP4) is another, and so is
    dropping its sound. None keeps the old answer, "only when trimmed".

    `ffmpeg=None` asks the system; the tests pass it explicitly so both
    worlds are covered on any machine.
    """
    if ffmpeg is None:
        ffmpeg = system_ffmpeg() is not None
    if ffmpeg:
        return {}
    if webm_needs_encoding is None:
        webm_needs_encoding = trimmed
    if webm_needs_encoding:
        return {"webm": EXPORT_UNAVAILABLE["webm"]}
    return {}


def estimate_size_mb(format_id: str, trimmed_seconds: float) -> float:
    """Rough export size for `format_id` over the trimmed range, in MB.

    A live figure next to each menu row is the point: GIF's "big above ~10
    seconds" is a sentence, "31.2 MB" is the answer. The per-second rates
    are the handoff's and are deliberately approximate -- a real encode
    depends on the content.
    """
    for fid, _glyph, _label, _note, rate in tokens.EXPORT_FORMATS:
        if fid != format_id:
            continue
        if rate is None:
            return tokens.EXPORT_FRAME_MB
        return round(trimmed_seconds * rate, 1)
    return 0.0
