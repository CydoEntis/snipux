"""Where a finished capture goes: the clipboard, or a file.

These lived in `app`, which left `overlay` and `pin.py` importing the
application controller from inside their own methods to reach them -- an
import cycle kept alive by deferring it. They need nothing from the
controller, so they sit here, below every view, and `app` re-exports
them for its own callers.

Every copy also lands in the copy history, for the same reason: it is
the one place all copies pass through.
"""

from .clipboard import (
    copy_file_to_clipboard,
    copy_image_to_clipboard,
    copy_text_to_clipboard,
    recopy,
)
from .files import (
    JPEG_SUFFIXES,
    _promised_paths,
    _unused_path,
    display_path,
    on_white,
    save_image,
    write_image,
)
from .history import (
    PinnedCopy,
    describe_copy,
    restore_copy,
    CopiedItem,
    _copy_history,
    clear_copy_history,
    copy_history,
    forget_copy,
    set_copy_history_listener,
)
from .later import save_image_later, saves_in_flight
from .wlcopy import copies_in_flight
