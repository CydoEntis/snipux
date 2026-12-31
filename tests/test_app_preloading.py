"""Warming up what the first editor would otherwise wait for."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from snipux.app import preloading


@pytest.fixture(autouse=True, scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_warming_the_player_makes_one_and_throws_it_away(monkeypatch):
    made = []

    class FakePlayer:
        def __init__(self):
            made.append(self)
            self.output = None
            self.deleted = False

        def setAudioOutput(self, output):
            self.output = output

        def deleteLater(self):
            self.deleted = True

    class FakeOutput:
        def __init__(self, parent):
            self.parent = parent

    import PySide6.QtMultimedia as multimedia

    monkeypatch.setattr(multimedia, "QMediaPlayer", FakePlayer)
    monkeypatch.setattr(multimedia, "QAudioOutput", FakeOutput)

    preloading.warm_the_player()

    (player,) = made
    assert player.output.parent is player
    assert player.deleted


@pytest.mark.parametrize("is_new", [True, False])
def test_the_bars_are_only_drawn_ahead_where_they_never_were(monkeypatch, is_new):
    import snipux.webui

    woken = []
    monkeypatch.setattr(snipux.webui, "is_new_here", lambda: is_new)
    monkeypatch.setattr(snipux.webui, "wake", lambda: woken.append(True))

    preloading.draw_the_first_bar_ahead()

    assert woken == ([True] if is_new else [])
