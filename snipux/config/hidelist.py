"""What Hide sensitive covers: whether it is on, and the user's own list."""

from __future__ import annotations

import re
import textwrap
from pathlib import Path

from .. import sensitive
from ..i18n import tr
from . import store


def load_hide_sensitive(config_dir: Path | None = None) -> bool:
    """Whether screenshots get sensitive text blacked out automatically.

    Off unless turned on: it reads the text of every capture and changes
    what gets exported, neither of which should start happening to someone
    who never asked for it.
    """
    return store.read(config_dir).get("hide_sensitive") is True


def save_hide_sensitive(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("hide_sensitive", bool(enabled), config_dir)


# The user's own hide list. A text file rather than keys in `config.json`,
# because this is the one preference people edit at length, copy between
# machines and keep in a dotfiles repo -- and because a list of phrases is
# unreadable as a JSON array of escaped strings.
#
# Three kinds of entry, each with its own section and its own note in the
# file, so the file explains itself to whoever opens it in an editor.
HIDE_LIST_SECTIONS = ("words", "labels", "patterns")
HIDE_LIST_MIN_LENGTH = 4

# A whole name in Chinese, Japanese or Korean is two or three characters, and
# one of those says as much as a Latin word does.
HIDE_LIST_MIN_LENGTH_DENSE = 2
# Written as comments, a "# " before each line of the translation, so no
# translation can turn a note into an entry by losing its "#".
_HIDE_LIST_PREAMBLE = tr(
    "Things Snipux should black out in your screenshots, beyond what it "
    "already finds on its own. One entry per line; lines starting with # "
    "are ignored. Edit this file here, or in Snipux Settings."
)
_HIDE_LIST_NOTES = {
    "words": tr("Text to hide wherever it appears: an address, an employer, a codename."),
    "labels": tr(
        "Field names whose value is hidden, the way `Password` already is: "
        "on the same line after a : or =, or in the box beside or beneath it."
    ),
    "patterns": tr("Regular expressions, for anyone who wants them:  ACME-\\d{6}"),
}


def _comment(text: str) -> list[str]:
    return ["# " + line for line in textwrap.wrap(text, 72)]


def hide_list_path(config_dir: Path | None = None) -> Path:
    """Where the user's own hide list lives -- beside `config.json`, so a
    backup of one folder takes the settings and the list together."""
    return store.config_path(config_dir).parent / "hide-list.txt"


def load_hide_list(config_dir: Path | None = None) -> dict[str, list[str]]:
    """The user's own entries, as `{"words": [...], "labels": [...],
    "patterns": [...]}`.

    Every failure -- no file, an unreadable one, a section name that is not
    one of ours, entries before any section -- is empty lists rather than an
    exception, the same rule `store.read` follows: a list someone mistyped
    must never be able to stop a capture.
    """
    entries: dict[str, list[str]] = {section: [] for section in HIDE_LIST_SECTIONS}
    try:
        text = hide_list_path(config_dir).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return entries

    section = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip().lower()
            section = name if name in HIDE_LIST_SECTIONS else None
            continue
        if section and line not in entries[section]:
            entries[section].append(line)
    return entries


def save_hide_list(
    words: list[str],
    labels: list[str],
    patterns: list[str],
    config_dir: Path | None = None,
) -> bool:
    """Write the three lists back, keeping the notes that explain the file.

    False (never an exception) if it cannot be written -- a read-only config
    directory is the caller's to report.
    """
    document = _comment(_HIDE_LIST_PREAMBLE)
    for section, lines in zip(HIDE_LIST_SECTIONS, (words, labels, patterns)):
        document += ["", f"[{section}]", *_comment(_HIDE_LIST_NOTES[section])]
        document += _tidy(lines)
    path = hide_list_path(config_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(document) + "\n", encoding="utf-8")
    except OSError:
        return False
    return True


def validate_hide_list(
    words: list[str], labels: list[str], patterns: list[str]
) -> list[str]:
    """Everything wrong with these entries, one complaint per bad line, each
    naming the line it is about. Empty when the list is fine.

    Checked before saving rather than while hiding: an entry that would
    black out half the screen, or a pattern that cannot compile, is a
    mistake to catch while the user is looking at it -- not one to discover
    from a capture that came out unusable.
    """
    complaints = []
    for section, lines in zip(HIDE_LIST_SECTIONS, (words, labels, patterns)):
        complaints_about = _pattern_complaints if section == "patterns" else _text_complaints
        for line in _tidy(lines):
            complaints += complaints_about(line)
    return complaints


def _text_complaints(line: str) -> list[str]:
    if sensitive.is_blank_entry(line):
        return [
            tr(
                "{entry} has no letters or digits in it, so it would never be found",
                entry=repr(line),
            )
        ]
    least = (
        HIDE_LIST_MIN_LENGTH_DENSE if sensitive.is_dense_entry(line) else HIDE_LIST_MIN_LENGTH
    )
    if len(line) < least:
        return [
            tr(
                "{entry} is too short. Use {least} characters or more, "
                "or ordinary text would be blacked out too.",
                entry=repr(line), least=least,
            )
        ]
    return []


def _pattern_complaints(line: str) -> list[str]:
    """A pattern is judged by what it accepts, not by its length: `\\d{6}`
    is short and precise, while one that matches empty text matches
    everywhere."""
    try:
        compiled = re.compile(line)
    except re.error as exc:
        return [tr("{entry} is not a valid pattern: {problem}", entry=repr(line), problem=exc)]
    if compiled.match(""):
        return [
            tr("{entry} would match everywhere, because it accepts empty text.", entry=repr(line))
        ]
    return []


def _tidy(lines: list[str]) -> list[str]:
    """Trimmed, blanks and comments dropped, order kept, duplicates removed."""
    kept: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and stripped not in kept:
            kept.append(stripped)
    return kept
