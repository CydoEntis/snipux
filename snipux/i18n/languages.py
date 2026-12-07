"""The languages snipux speaks, and how many forms a counted word has in each.

Nothing here imports anything, so `config` can name the choices without
pulling in the rest of the package.
"""

from __future__ import annotations

ENGLISH = "en"

# The setting's value for "whatever the system is in".
SYSTEM = "system"

# Each by its own name, which is how someone who cannot read English finds
# theirs in a list. English is the source text and has no catalog.
LANGUAGES: dict[str, str] = {
    ENGLISH: "English",
    "es": "Español",
    "pt_BR": "Português (Brasil)",
    "de": "Deutsch",
    "fr": "Français",
    "ja": "日本語",
    "zh_CN": "简体中文",
}

TRANSLATED = tuple(code for code in LANGUAGES if code != ENGLISH)

# One form for every count: "1 件" and "3 件" are spelt the same.
_ONE_FORM = {"ja", "zh_CN"}
# Zero takes the singular too: "0 modification", "0 alteração".
_ZERO_IS_ONE = {"fr", "pt_BR"}


def plural_forms(language: str) -> int:
    """How many forms a catalog gives a counted entry in `language`."""
    return 1 if language in _ONE_FORM else 2


def plural_index(language: str, count: int) -> int:
    """Which of those forms `count` takes."""
    if language in _ONE_FORM:
        return 0
    if language in _ZERO_IS_ONE:
        return 0 if count in (0, 1) else 1
    return 0 if count == 1 else 1


def language_for_locale(name: str) -> str:
    """The language for a system locale named like `de_DE` or `pt_PT`, or
    English for one snipux does not speak.

    Portuguese from anywhere gets Brazil's: closer than English for any
    reader of it. Chinese only where it is written in simplified
    characters, as it is in mainland China and Singapore; a reader of
    traditional characters gets English, as anyone else does.
    """
    language, _, territory = name.replace("-", "_").partition("_")
    if language == "pt":
        return "pt_BR"
    if language == "zh":
        return "zh_CN" if territory.split("_")[0] in ("CN", "SG", "Hans") else ENGLISH
    return language if language in LANGUAGES else ENGLISH
