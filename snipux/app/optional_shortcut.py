"""The shortcuts that may be off: binding them, beside the snip one."""

from __future__ import annotations

from abc import ABC, abstractmethod

from snipux import platform, setup_desktop


class OptionalShortcut(ABC):
    """What was wanted when Settings was opened, to compare with what it
    saves. Unlike the snip shortcut it may be off, and an install from before
    there was one has it wanted but not bound."""

    def __init__(self):
        self._noted: str | None = None

    @abstractmethod
    def _wanted(self) -> str | None: ...

    @abstractmethod
    def _bind(self) -> str: ...

    @abstractmethod
    def _is_held(self) -> bool: ...

    @abstractmethod
    def _keep_problem(self, problem: str | None) -> None: ...

    def bind_at_startup(self) -> str | None:
        """Register it with Windows. What went wrong, if it was wanted and
        could not be had: off is the user's own choice."""
        message = self._bind()
        problem = message if self._wanted() is not None and not self._is_held() else None
        self._keep_problem(problem)
        return problem

    def note(self) -> None:
        self._noted = self._wanted()

    def bind_if_changed(self) -> str:
        """What binding it reported, or "" where there was nothing to do: it
        is the one Settings opened on, and is bound or off as it should be."""
        wanted = self._wanted()
        try:
            as_it_should_be = self._is_held() == (wanted is not None)
            if wanted == self._noted and as_it_should_be:
                return ""
            self._noted = wanted
            return self._bind()
        except platform.UnimplementedPlatformError:
            return ""


class RecordShortcut(OptionalShortcut):
    def _wanted(self) -> str | None:
        return setup_desktop.load_record_shortcut()

    def _bind(self) -> str:
        return platform.current.bind_record_shortcut()

    def _is_held(self) -> bool:
        return platform.current.holds_record_shortcut()

    def _keep_problem(self, problem: str | None) -> None:
        platform.current.record_shortcut_problem = problem


class ToolShortcut(OptionalShortcut):
    def __init__(self, action: setup_desktop.ShortcutAction):
        super().__init__()
        self._action = action

    def _wanted(self) -> str | None:
        return setup_desktop.load_action_shortcut(self._action)

    def _bind(self) -> str:
        return platform.current.bind_tool_shortcut(self._action)

    def _is_held(self) -> bool:
        return platform.current.holds_tool_shortcut(self._action)

    def _keep_problem(self, problem: str | None) -> None:
        platform.current.tool_shortcut_problems[self._action] = problem


class HistoryShortcut(OptionalShortcut):
    def _wanted(self) -> str | None:
        return setup_desktop.load_history_shortcut()

    def _bind(self) -> str:
        return platform.current.bind_history_shortcut()

    def _is_held(self) -> bool:
        return platform.current.holds_history_shortcut()

    def _keep_problem(self, problem: str | None) -> None:
        platform.current.history_shortcut_problem = problem
