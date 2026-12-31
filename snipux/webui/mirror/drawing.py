"""Which function describes a widget, and which does what was asked of it."""

from __future__ import annotations

from functools import lru_cache
from typing import Callable

Describe = Callable[..., dict]
Act = Callable[..., None]

_describers: dict[str, Describe] = {}
_acts: dict[tuple[str, str], Act] = {}


def draws(*classes: str) -> Callable[[Describe], Describe]:
    """Describe widgets of these classes and theirs under them. A name is
    `package.module.Class`, without the leading `snipux.` for Snipux's own.
    The function gets (widget, mirror) and returns the node: `kind` and
    whatever its component needs."""

    def keep(function: Describe) -> Describe:
        for name in classes:
            _describers[name] = function
        return function

    return keep


def answers(name: str, *classes: str) -> Callable[[Act], Act]:
    """Do `name` when the page asks it of one of these classes. The function
    gets (widget, value)."""

    def keep(function: Act) -> Act:
        for each in classes:
            _acts[each, name] = function
        return function

    return keep


@lru_cache(maxsize=None)
def describer_of(kind: type) -> Describe | None:
    return next((_describers[name] for name in _names(kind) if name in _describers), None)


@lru_cache(maxsize=None)
def act_of(kind: type, name: str) -> Act | None:
    return next((_acts[each, name] for each in _names(kind) if (each, name) in _acts), None)


def _names(kind: type) -> list[str]:
    return [
        f"{each.__module__}.{each.__qualname__}".removeprefix("snipux.") for each in kind.__mro__
    ]
