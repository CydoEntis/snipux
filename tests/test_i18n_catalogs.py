"""Every catalog against the source: each text asked for has a translation in
every language, nothing is translated that nobody asks for, and a
translation keeps the English's placeholders and keys.

Read from the source, not run, so a text in a window no test opens is still
checked. `python -m tests.translations` lists what is missing.
"""

from __future__ import annotations

import re

import pytest

from snipux.i18n import TRANSLATED, languages
from tests import translations

CALLS = translations.calls()
KEYS = translations.keys()
COUNTED = {call.text: call for call in CALLS if call.kind == "ntr" and call.text}
# A key combination a translation must keep as it is: what to press is what
# the keyboard says, in every language.
SHORTCUT = re.compile(r"\b(?:Ctrl|Alt|Shift|Super)(?:\+(?:[A-Z][A-Za-z0-9]*|[0-9]))+")


def _english_placeholders(call: translations.Call) -> set[str]:
    found = translations.placeholders(call.text)
    return found | translations.placeholders(call.plural) if call.plural else found


def test_every_text_asked_for_is_a_literal():
    """A text made up as the program runs cannot be in a catalog."""
    assert [call.where for call in CALLS if call.text is None] == []


def test_the_source_asks_for_text():
    assert len(KEYS) > 500
    assert COUNTED


def test_one_text_is_counted_or_not_never_both():
    plain = {call.text for call in CALLS if call.kind == "tr"}

    assert plain & set(COUNTED) == set()


@pytest.mark.parametrize("language", TRANSLATED)
class TestEachCatalog:
    def test_every_text_is_translated(self, language):
        entries = translations.catalog(language)

        missing = [call.where + " " + text for text, call in KEYS.items() if text not in entries]
        assert missing == []

    def test_nothing_is_translated_that_nobody_asks_for(self, language):
        stale = [text for text in translations.catalog(language) if text not in KEYS]

        assert stale == []

    def test_each_entry_is_text_or_its_counted_forms(self, language):
        forms = languages.plural_forms(language)
        wrong = [
            text
            for text, entry in translations.catalog(language).items()
            if (
                not (isinstance(entry, list) and len(entry) == forms and all(entry))
                if text in COUNTED
                else not (isinstance(entry, str) and entry.strip())
            )
        ]

        assert wrong == []

    def test_placeholders_are_the_englishs(self, language):
        wrong = []
        for text, entry in translations.catalog(language).items():
            call = KEYS.get(text)
            if call is None:
                continue
            english = _english_placeholders(call)
            for form in entry if isinstance(entry, list) else [entry]:
                found = translations.placeholders(form)
                # A singular may spell its one out instead of using {n}.
                if not found <= english | {"n"} or (call.kind == "tr" and found != english):
                    wrong.append(f"{call.where} {text!r} -> {form!r}")

        assert wrong == []

    def test_counted_forms_keep_the_count(self, language):
        entries = translations.catalog(language)
        missing = [
            text
            for text, call in COUNTED.items()
            if isinstance(entries.get(text), list)
            and "n" in translations.placeholders(call.plural)
            and "n" not in translations.placeholders(entries[text][-1])
        ]

        assert missing == []

    def test_key_combinations_are_kept(self, language):
        lost = []
        for text, entry in translations.catalog(language).items():
            forms = entry if isinstance(entry, list) else [entry]
            for shortcut in SHORTCUT.findall(text):
                if not all(shortcut in form for form in forms):
                    lost.append(f"{text!r}: {shortcut}")

        assert lost == []
