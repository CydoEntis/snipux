"""Export asking where to, and the footer saying what is so."""

from __future__ import annotations

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from player_support import (
    _FakeExporter,
    _recording,
    exporting,  # noqa: F401 - a fixture
    qapp,  # noqa: F401 - a fixture
    windows,  # noqa: F401 - a fixture
)

from snipux import setup_desktop
from snipux.player import saving
from snipux.player.export import CopyExport
from snipux.webui.mirror import Mirror


@pytest.fixture
def window(windows, tmp_path, exporting):
    return windows(_recording(tmp_path, "clip.mp4"))


@pytest.fixture
def edited(window):
    window.state.duration = 10.0
    window.state.start, window.state.end = 2.0, 6.0
    window.edit.touch()
    return window


@pytest.fixture
def asked(monkeypatch):
    """What the window was opened on; `answer` is what is picked in it."""
    seen = {"answer": None, "times": []}

    def ask_where(_window, suggested, formats):
        seen["times"].append((suggested, formats))
        return seen["answer"]

    monkeypatch.setattr("snipux.player.exporting.ask_where", ask_where)
    return seen


def _standing(window) -> tuple[str, str, str]:
    outcome = window.status.outcome
    return outcome.word, outcome.path.name, outcome.changed


class TestAsking:
    def test_a_good_name_and_every_type_there_is(self, edited, asked, tmp_path):
        edited.exporting.run()

        assert asked["times"] == [(tmp_path / "clip (trimmed).mp4", ["mp4", "webm", "gif"])]
        assert _FakeExporter.made == [] and not edited.exporting.busy

    def test_the_type_picked_is_the_one_written_that_once(self, edited, asked, tmp_path):
        asked["answer"] = tmp_path / "for Ann.gif"

        edited.exporting.run()

        made = _FakeExporter.made[0]
        assert (made.destination, made.format_id) == (asked["answer"], "gif")
        assert edited.exporting.format == "mp4"

    def test_the_next_starts_in_the_folder_of_the_last(self, edited, asked, tmp_path):
        (tmp_path / "Ann").mkdir()
        asked["answer"] = tmp_path / "Ann" / "one.mp4"
        edited.exporting.run()

        edited.exporting.run()

        assert asked["times"][1][0] == tmp_path / "Ann" / "clip (trimmed).mp4"

    def test_never_over_the_recording(self, edited, asked, tmp_path):
        asked["answer"] = tmp_path / "clip.mp4"

        edited.exporting.run()

        assert _FakeExporter.made == [] and not edited.status.is_good

    def test_what_was_to_be_replaced_is(self, edited, asked, tmp_path):
        asked["answer"] = tmp_path / "old.mp4"
        asked["answer"].write_bytes(b"old")
        edited.exporting.run()

        # An exporter leaves a file that is there alone.
        second = tmp_path / "old 2.mp4"
        second.write_bytes(b"new")
        edited.exporting.finish(str(second))

        assert asked["answer"].read_bytes() == b"new" and not second.exists()

    def test_not_when_switched_off_or_told_not_to(self, edited, asked):
        edited.exporting.run(ask=False)
        setup_desktop.save_ask_where_to_export(False)
        edited.exporting.run()

        assert asked["times"] == [] and len(_FakeExporter.made) == 2

    def test_copy_does_not_ask(self, edited, asked):
        edited.exporting.copy_file()

        assert asked["times"] == [] and len(_FakeExporter.made) == 1

    def test_the_arrow_has_the_other_way(self, edited, asked):
        assert "quiet" in [row[0] for row in edited.menus.export_rows()]
        setup_desktop.save_ask_where_to_export(False)
        assert "ask" in [row[0] for row in edited.menus.export_rows()]

        edited.menus._export_picked("ask")

        assert len(asked["times"]) == 1

    def test_an_unchanged_recording_is_written_as_it_is(self, window, asked, tmp_path):
        (tmp_path / "clip.mp4").write_bytes(b"as it was")
        asked["answer"] = tmp_path / "Holiday.mp4"

        window.exporting.run()
        assert isinstance(window.exporting.exporter, CopyExport)
        for _turn in range(200):
            if not window.exporting.busy:
                break
            QTest.qWait(10)

        assert asked["answer"].read_bytes() == b"as it was"
        assert sorted(path.name for path in tmp_path.glob("*.mp4")) == ["Holiday.mp4", "clip.mp4"]


class TestWhatWasPicked:
    @pytest.mark.parametrize("typed, picked, wanted", [
        ("a.mp4", 0, "a.mp4"), ("a", 0, "a.mp4"), ("a.gif", 0, "a.gif"),
        # The type was changed, and the name left as it was.
        ("a.mp4", 1, "a.webm"), ("v1.2", 2, "v1.2.gif"),
    ])
    def test_the_name_ends_in_what_it_is(
        self, monkeypatch, tmp_path, qapp, typed, picked, wanted
    ):
        def answer(_parent, _title, _start, filters):
            return str(tmp_path / typed), filters.split(";;")[picked]

        monkeypatch.setattr(QFileDialog, "getSaveFileName", answer)

        chosen = saving.ask_where(None, tmp_path / "x.mp4", ["mp4", "webm", "gif"])

        assert chosen == tmp_path / wanted

    def test_nothing_is_replaced_that_was_not_asked_about(self, monkeypatch, tmp_path, qapp):
        (tmp_path / "a.gif").write_bytes(b"")
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            lambda _parent, _title, _start, filters: (
                str(tmp_path / "a.mp4"), filters.split(";;")[1]
            ),
        )

        assert saving.ask_where(None, tmp_path / "x.mp4", ["mp4", "gif"]) == tmp_path / "a 2.gif"


class TestTheFooter:
    def test_opened_edited_and_exported(self, window, tmp_path):
        assert _standing(window) == ("Opened from", "clip.mp4", "")

        window.state.duration = 10.0
        window.state.start, window.state.end = 2.0, 6.0
        window.edit.touch()
        window._sync_chrome()
        assert _standing(window) == (
            "Original untouched in", "clip.mp4", "Changes not exported yet"
        )

        window.exporting.run()
        window._sync_chrome()
        assert _standing(window) == ("Exported to", "clip (trimmed).mp4", "")
        assert Mirror(window).node(window.status)["state"] == "done"

    def test_without_asking_it_says_where_to(self, edited):
        setup_desktop.save_ask_where_to_export(False)
        edited._sync_chrome()

        doing = Mirror(edited).node(edited.status)["doing"]

        assert _standing(edited)[:2] == ("Exports to", "clip (trimmed).mp4")
        assert [one["id"] for one in doing] == ["folder", "change", "copyPath"]
