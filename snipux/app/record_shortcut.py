"""The record shortcut: binding it, beside the snip one."""

from __future__ import annotations

from snipux import platform, setup_desktop


class RecordShortcut:
    """What was wanted when Settings was opened, to compare with what it
    saves. Unlike the snip shortcut it may be off, and an install from before
    there was one has it wanted but not bound."""

    def __init__(self):
        self._noted: str | None = None

    def bind_at_startup(self) -> str | None:
        """Register it with Windows. What went wrong, if it was wanted and
        could not be had: off is the user's own choice."""
        message = platform.current.bind_record_shortcut()
        wanted = setup_desktop.load_record_shortcut() is not None
        problem = message if wanted and not platform.current.holds_record_shortcut() else None
        platform.current.record_shortcut_problem = problem
        return problem

    def note(self) -> None:
        self._noted = setup_desktop.load_record_shortcut()

    def bind_if_changed(self) -> str:
        """What binding it reported, or "" where there was nothing to do: it
        is the one Settings opened on, and is bound or off as it should be."""
        wanted = setup_desktop.load_record_shortcut()
        try:
            as_it_should_be = platform.current.holds_record_shortcut() == (wanted is not None)
            if wanted == self._noted and as_it_should_be:
                return ""
            self._noted = wanted
            return platform.current.bind_record_shortcut()
        except platform.UnimplementedPlatformError:
            return ""
