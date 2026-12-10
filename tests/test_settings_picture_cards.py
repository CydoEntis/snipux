"""The picture cards stack where they do not fit side by side."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from snipux.settings import kit


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def cards(qapp):
    options = [(n, n, "A line about " + n, lambda _painter, _rect: None) for n in ("a", "b")]
    cards = kit.PictureCards(options, "a")
    cards.show()
    yield cards
    cards.close()


def test_side_by_side_with_room(cards, qapp):
    cards.resize(900, 220)
    qapp.processEvents()

    assert cards.buttons["a"].y() == cards.buttons["b"].y()


def test_stacked_without_it(cards, qapp):
    cards.resize(cards.minimumSizeHint().width(), 500)
    qapp.processEvents()

    assert cards.buttons["b"].y() > cards.buttons["a"].y()
