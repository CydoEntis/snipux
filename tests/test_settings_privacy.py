"""Settings -> Privacy: the user's own hide list."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import setup_desktop
from snipux.settings.pages.privacy import PrivacyPage
from snipux.settings.pages.privacy import page as privacy_page
from snipux.settings.writer import Writer


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def opened(monkeypatch):
    """Nothing is ever really opened."""
    urls = []

    def open_url(url):
        urls.append(url.toLocalFile())
        return True

    monkeypatch.setattr(QDesktopServices, "openUrl", open_url)
    return urls


@pytest.fixture
def build(tmp_path):
    def make() -> PrivacyPage:
        writer = Writer(tmp_path)
        saved, failed = [], []
        writer.saved.connect(saved.append)
        writer.failed.connect(failed.append)
        page = PrivacyPage(writer)
        page.saved, page.failed = saved, failed
        return page

    return make


def add(page, section: str, text: str) -> None:
    block = page.blocks[section]
    block.field.setText(text)
    block.add_button.click()


def tags(page, section: str) -> list[str]:
    return [tag.text for tag in page.blocks[section].tags]


def stored(tmp_path, section: str) -> list[str]:
    return setup_desktop.load_hide_list(tmp_path)[section]


def test_opening_it_writes_nothing(build, tmp_path):
    build().grab()

    assert list(tmp_path.iterdir()) == []


def test_it_opens_showing_what_is_stored(build, tmp_path):
    setup_desktop.save_hide_list(
        ["Acme Corporation", "12 Maple Street"], ["Employee ID"], [r"ACME-\d{6}"], tmp_path
    )

    page = build()

    assert tags(page, "words") == ["Acme Corporation", "12 Maple Street"]
    assert tags(page, "labels") == ["Employee ID"]
    assert tags(page, "patterns") == [r"ACME-\d{6}"]
    assert "2" in page.blocks["words"].title.text()


def test_there_is_a_list_for_each_kind_of_entry(build):
    assert tuple(build().blocks) == setup_desktop.HIDE_LIST_SECTIONS


class TestAdding:
    def test_add_saves_at_once_and_empties_the_field(self, build, tmp_path):
        page = build()

        add(page, "words", "  Acme Corporation  ")

        assert stored(tmp_path, "words") == ["Acme Corporation"]
        assert tags(page, "words") == ["Acme Corporation"]
        assert page.blocks["words"].field.text() == ""
        assert page.saved == ["hide_list"]

    def test_enter_adds_too(self, build, tmp_path):
        page = build()
        page.blocks["labels"].field.setText("Employee ID")

        QTest.keyClick(page.blocks["labels"].field, Qt.Key.Key_Return)

        assert stored(tmp_path, "labels") == ["Employee ID"]

    @pytest.mark.parametrize("text", ["", "   "])
    def test_a_blank_is_ignored(self, build, text):
        page = build()

        page.blocks["words"].field.setText(text)
        QTest.keyClick(page.blocks["words"].field, Qt.Key.Key_Return)

        assert not page.blocks["words"].add_button.isEnabled()
        assert page.saved == []

    def test_a_repeat_is_ignored(self, build, tmp_path):
        page = build()
        add(page, "words", "Acme Corporation")

        add(page, "words", "Acme Corporation")

        assert stored(tmp_path, "words") == ["Acme Corporation"]
        assert page.saved == ["hide_list"]

    def test_a_half_typed_pattern_says_so_and_cannot_be_added(self, build, tmp_path):
        page = build()
        block = page.blocks["patterns"]

        block.field.setText("ACME-[0-9")

        assert block.error.text() == "Not a valid regular expression yet."
        assert not block.error.isHidden()
        assert not block.add_button.isEnabled()
        QTest.keyClick(block.field, Qt.Key.Key_Return)
        assert page.saved == []

        block.field.setText("ACME-[0-9]")

        assert block.error.isHidden()
        assert block.add_button.isEnabled()

    @pytest.mark.parametrize(
        "section, text",
        [
            ("words", "bob"),
            ("words", "...."),
            ("words", "#hashtag"),
            ("labels", "[words]"),
            ("patterns", "x*"),
        ],
    )
    def test_an_entry_that_cannot_work_is_never_saved(self, build, section, text):
        page = build()

        add(page, section, text)
        QTest.keyClick(page.blocks[section].field, Qt.Key.Key_Return)

        assert not page.blocks[section].error.isHidden()
        assert page.saved == []

    def test_a_write_that_fails_keeps_what_was_typed(self, build, monkeypatch):
        monkeypatch.setattr(setup_desktop, "save_hide_list", lambda *args: False)
        page = build()

        add(page, "words", "Acme Corporation")

        assert page.failed
        assert page.blocks["words"].field.text() == "Acme Corporation"
        assert tags(page, "words") == []


def test_removing_a_tag_saves_at_once(build, tmp_path):
    setup_desktop.save_hide_list(["Acme Corporation", "12 Maple Street"], [], [], tmp_path)
    page = build()

    page.blocks["words"].tags[0].remove_button.click()

    assert stored(tmp_path, "words") == ["12 Maple Street"]
    assert tags(page, "words") == ["12 Maple Street"]


class TestAFileEditedByHand:
    def test_an_edit_made_meanwhile_is_not_undone(self, build, tmp_path):
        page = build()
        setup_desktop.save_hide_list(["Project Nightjar"], ["Employee ID"], [], tmp_path)

        add(page, "words", "Acme Corporation")

        assert stored(tmp_path, "words") == ["Project Nightjar", "Acme Corporation"]
        assert stored(tmp_path, "labels") == ["Employee ID"]

    def test_coming_back_to_the_window_shows_it(self, build, tmp_path):
        page = build()
        setup_desktop.save_hide_list(["Project Nightjar"], [], [], tmp_path)

        QApplication.sendEvent(page, QEvent(QEvent.Type.WindowActivate))

        assert tags(page, "words") == ["Project Nightjar"]

    def test_a_bad_line_is_called_out_and_not_dropped(self, build, tmp_path):
        setup_desktop.save_hide_list(["bob"], [], [], tmp_path)
        page = build()
        assert "bob" in page.blocks["words"].problems.text()
        assert not page.blocks["words"].problems.isHidden()

        add(page, "words", "Acme Corporation")

        assert stored(tmp_path, "words") == ["bob", "Acme Corporation"]

        page.blocks["words"].tags[0].remove_button.click()

        assert page.blocks["words"].problems.isHidden()


class TestTheFile:
    def test_it_says_where_the_file_is(self, build, tmp_path):
        assert build().file.path.text() == str(setup_desktop.hide_list_path(tmp_path))

    def test_open_file_makes_it_first_if_need_be(self, build, tmp_path, opened):
        page = build()

        page.file.open_button.click()

        path = setup_desktop.hide_list_path(tmp_path)
        assert path.exists()
        assert opened == [path.as_posix()]

    def test_open_file_leaves_an_existing_one_as_it_is(self, build, tmp_path, opened):
        path = setup_desktop.hide_list_path(tmp_path)
        path.write_text("# mine\n[words]\nProject Nightjar\n", encoding="utf-8")
        page = build()

        page.file.open_button.click()

        assert path.read_text(encoding="utf-8") == "# mine\n[words]\nProject Nightjar\n"
        assert page.saved == []

    def test_says_when_it_cannot_be_opened(self, build, monkeypatch):
        monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: False)
        page = build()

        page.file.open_button.click()

        assert page.failed == ["Could not open the file."]


class TestManyAtOnce:
    def test_a_pasted_list_is_added_in_one_go_without_what_cannot_be(self, build, tmp_path):
        setup_desktop.save_hide_list(["Acme Corporation"], [], [], tmp_path)
        page = build()
        many = [f"Project {number:03}" for number in range(200)]

        page.blocks["words"].many_added.emit(["Acme Corporation", "bob", *many, many[0]])

        assert stored(tmp_path, "words") == ["Acme Corporation", *many]
        assert page.saved == ["hide_list"]

    def test_several_are_removed_together(self, build, tmp_path):
        setup_desktop.save_hide_list(["Acme One", "Acme Two", "Acme Three"], [], [], tmp_path)
        page = build()

        page.blocks["words"].many_removed.emit(["Acme One", "Acme Three"])

        assert stored(tmp_path, "words") == ["Acme Two"]
        assert page.saved == ["hide_list"]

    def test_they_are_brought_in_from_a_file_and_saved_out_again(
        self, build, tmp_path, monkeypatch
    ):
        source, target = tmp_path / "in.txt", tmp_path / "out.txt"
        source.write_text("\ufeffAcme One\r\n\r\n  Acme Two \r\nbob\r\n", encoding="utf-8")
        monkeypatch.setattr(
            privacy_page.QFileDialog, "getOpenFileName", lambda *args: (str(source), "")
        )
        monkeypatch.setattr(
            privacy_page.QFileDialog, "getSaveFileName", lambda *args: (str(target), "")
        )
        page = build()

        page.blocks["words"].file_wanted.emit()
        page.blocks["words"].file_asked.emit()

        assert stored(tmp_path, "words") == ["Acme One", "Acme Two"]
        assert target.read_text(encoding="utf-8") == "Acme One\nAcme Two\n"
