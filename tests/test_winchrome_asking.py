"""A question drawn with Entis is answered like Qt's own box."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from review_support import qapp  # noqa: F401
from snipux.webui.mirror import Mirror
from snipux.winchrome import asking

Button = QMessageBox.StandardButton
DISCARD = Button.Discard | Button.Cancel


@pytest.fixture(autouse=True)
def nothing_has_quit(qapp):  # noqa: F811
    """After a `quit()` in an earlier test every loop ends as it starts, this
    box's too, until the application had one of its own again."""
    QTimer.singleShot(0, qapp.quit)
    qapp.exec()


def _box(*buttons) -> asking.AskBox:
    return asking.AskBox(None, "question", "Discard changes?", "It is not saved.", *buttons)


def _answer(box, press) -> Button:
    QTimer.singleShot(0, lambda: press(box))
    return box.ask()


@pytest.mark.parametrize("place, answer", [(0, Button.Cancel), (1, Button.Discard)])
def test_a_button_pressed_on_the_page_is_the_answer(qapp, place, answer):  # noqa: F811
    def press(box):
        mirror = Mirror(box)
        mirror.act(mirror.describe()["buttons"][place]["id"], "press", None)

    assert _answer(_box(DISCARD), press) == answer


@pytest.mark.parametrize("buttons, answer", [
    (DISCARD, Button.Cancel), (Button.Yes | Button.No, Button.No), (Button.Ok, Button.Ok),
])
def test_closing_it_takes_the_way_out(qapp, buttons, answer):  # noqa: F811
    assert _answer(_box(buttons), lambda box: box.reject()) == answer


@pytest.mark.parametrize("buttons, default, ready", [
    ((DISCARD,), None, "Cancel"),
    ((Button.Save | DISCARD,), Button.Save, "Save"),
    ((Button.Yes | Button.No,), Button.No, "No"),
])
def test_return_never_throws_anything_away_by_itself(qapp, buttons, default, ready):  # noqa: F811
    box = _box(*buttons, *([default] if default else []))

    assert [each.text().replace("&", "") for each in box.buttons if each.isDefault()] == [ready]


def test_the_name_of_the_app_is_no_title(qapp):  # noqa: F811
    node = Mirror(asking.AskBox(None, "question", "Snipux", "Save it?", Button.Save)).describe()

    assert (node["says"], node["more"]) == ("Save it?", "")


def test_it_is_as_tall_as_the_page_needs(qapp):  # noqa: F811
    box = _box(DISCARD)
    mirror = Mirror(box)

    mirror.act(mirror.describe()["id"], "fit", 312)

    assert box.height() == 312


def test_words_kept_back_for_the_page_come_out_without_one(qapp, monkeypatch):  # noqa: F811
    class NoPage(asking.QWidget):
        is_drawing = False

    box = _box(DISCARD)
    box.entis = NoPage(box)
    box.leave_to_the_page()
    assert not box.heading.mask().isEmpty()
    box.show()
    box.entis.hide()
    QApplication.processEvents()

    assert box.heading.mask().isEmpty()
    box.close()


def test_without_entis_it_is_qts_own_box(qapp, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SNIPUX_UI", "qt")
    monkeypatch.setattr(QMessageBox, "question", lambda *asked: asked)

    assert asking.question(None, "a", "b", DISCARD) == (None, "a", "b", DISCARD)


def test_only_the_window_it_belongs_to_waits_for_the_answer(qapp):  # noqa: F811
    window, other = QWidget(), QWidget()
    for each in (window, other):
        each.show()
    box = asking.AskBox(window, "question", "Discard changes?", "It is not saved.", DISCARD)
    blocked = []

    def look(box):
        blocked.append(box.windowModality())
        box.reject()

    _answer(box, look)
    assert blocked == [Qt.WindowModality.WindowModal]
