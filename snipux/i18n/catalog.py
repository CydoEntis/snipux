"""Turning English text into the chosen language.

A catalog is one JSON object per language, in `catalogs/`: the English text
as the key, the translation as the value. A counted entry is keyed by its
English singular and holds a list, one form per `languages.plural_forms`.

The language is decided once, the first time anything is translated, and
kept for the life of the process: much of the text is translated as its
module is imported, so a change could never reach all of it. That is why
the setting says it applies the next time snipux starts.

Whatever is missing or malformed -- no file, no entry, the wrong kind of
entry, a placeholder the translation got wrong -- is the English. Text a
user cannot read is a bug; a window that will not open over it is worse.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .languages import ENGLISH, LANGUAGES, plural_forms, plural_index


def catalogs_dir() -> Path:
    """Where the JSON files are. A PyInstaller bundle unpacks data files under
    `sys._MEIPASS` rather than beside the code (as `design.PACKAGE_DIR`
    does for icons, which this cannot import without loading Qt)."""
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root is not None:
        return Path(bundle_root) / "snipux" / "i18n" / "catalogs"
    return Path(__file__).resolve().parent / "catalogs"


def read_catalog(language: str, folder: Path | None = None) -> dict:
    """`language`'s entries, or none for English or a file that cannot be
    read."""
    if language == ENGLISH:
        return {}
    path = (folder or catalogs_dir()) / f"{language}.json"
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return entries if isinstance(entries, dict) else {}


class _Active:
    """The language in use and its entries; None until first asked."""

    language: str | None = None
    entries: dict = {}


def set_language(language: str, folder: Path | None = None) -> None:
    """Use `language` from now on; English for one snipux does not speak.
    The app calls this once at start, and tests to pick one."""
    _Active.language = language if language in LANGUAGES else ENGLISH
    _Active.entries = read_catalog(_Active.language, folder)


def language() -> str:
    """The language in use, deciding it from the setting if nothing has
    yet."""
    if _Active.language is None:
        from .choice import first_language

        set_language(first_language())
    return _Active.language


def tr(text: str, /, **values) -> str:
    """`text` in the chosen language, with `{name}` placeholders filled from
    `values` after translating -- so a translation may move them."""
    language()
    translated = _Active.entries.get(text)
    if not isinstance(translated, str):
        translated = text
    return _filled(translated, text, values)


def ntr(singular: str, plural: str, count: int, /, **values) -> str:
    """A counted phrase -- "1 change", "3 changes" -- in the chosen language,
    with `{n}` filled with `count` along with `values`."""
    english = singular if count == 1 else plural
    chosen = language()
    forms = _Active.entries.get(singular)
    if isinstance(forms, list) and len(forms) == plural_forms(chosen):
        form = forms[plural_index(chosen, count)]
        translated = form if isinstance(form, str) else english
    else:
        translated = english
    return _filled(translated, english, {"n": count, **values})


def _filled(translated: str, english: str, values: dict) -> str:
    """Text with no values is left alone, so a literal brace in one is not
    mistaken for a placeholder."""
    if not values:
        return translated
    try:
        return translated.format(**values)
    except (KeyError, IndexError, ValueError):
        return english.format(**values)
