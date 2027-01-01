"""What Settings shows of CHANGELOG.md."""

from __future__ import annotations

from review_support import qapp  # noqa: F401
from snipux import updates
from snipux.settings.pages.updates.changes import Changes, rich
from snipux.updates.changelog import read

TEXT = """# Changelog

Words about it.

## Unreleased

- **Loose.** One with
  a second line.

### Fixed

- A fix.

## 1.2.0 — 2026-12-13

### Added

- A thing with `code`.

## 1.1.0 — 2026-12-01
"""


def test_it_is_read_by_version_and_part():
    unreleased, newest, empty = read(TEXT)

    assert unreleased.version == ""
    assert unreleased.parts == [
        ("", ["**Loose.** One with a second line."]), ("Fixed", ["A fix."]),
    ]
    assert (newest.version, newest.date) == ("1.2.0", "2026-12-13")
    assert empty.parts == []


def test_a_version_with_nothing_in_it_is_left_out(tmp_path):
    file = tmp_path / "CHANGELOG.md"
    file.write_text(TEXT, encoding="utf-8")

    found = updates.newest_changes((tmp_path / "missing.md", file))

    assert [each.version for each in found] == ["", "1.2.0"]
    assert updates.newest_changes((tmp_path / "missing.md",)) == []


def test_this_checkouts_own_is_found():
    assert updates.newest_changes()


def test_markdown_is_shown_as_it_means():
    assert rich("**Bold & bright.** A [link](docs/x.md) -- and <more>") == (
        "<b>Bold &amp; bright.</b> A link – and &lt;more&gt;"
    )
    assert "snipux --setup" in rich("Run `snipux --setup`")


def test_what_has_no_number_yet_is_told_by_the_one_before(qapp):  # noqa: F811
    told = Changes(read(TEXT)[:2]).described()

    assert [each["title"] for each in told] == ["New since 1.2.0", "Snipux 1.2.0"]
    assert told[0]["date"] == ""
    assert "2026" in told[1]["date"]
