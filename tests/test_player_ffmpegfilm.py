"""The filmstrip as ffmpeg makes it, and what else waits for the picture."""

from __future__ import annotations

import sys
import time

import pytest
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication

from player_support import qapp  # noqa: F401 - a fixture

from snipux.player.ffmpegfilm import FfmpegFilm

# Answers as ffmpeg does, with a red picture for whatever it is asked.
_FAKE = """#!{python}
import base64, sys
sys.stdout.buffer.write(base64.b64decode({picture!r}))
"""
_RED_BMP = (
    "Qk06AAAAAAAAADYAAAAoAAAAAQAAAAEAAAABABgAAAAAAAQAAADEDgAAxA4AAAAAAAAAAAAAAAD/AA=="
)


@pytest.fixture
def fake(tmp_path):
    if sys.platform == "win32":
        pytest.skip("a script is not a program there")
    path = tmp_path / "ffmpeg"
    path.write_text(_FAKE.format(python=sys.executable, picture=_RED_BMP))
    path.chmod(0o755)
    return str(path)


def _wait_for(film) -> tuple[dict, list]:
    cells, ended = {}, []
    film.cell_ready.connect(lambda cell, image: cells.setdefault(cell, image))
    film.finished.connect(lambda: ended.append(True))
    until = time.monotonic() + 20
    while not ended and time.monotonic() < until:
        QApplication.processEvents()
        time.sleep(0.005)
    return cells, ended


def test_every_cell_comes_and_then_it_is_whole(qapp, fake, tmp_path):  # noqa: F811
    cells, ended = _wait_for(FfmpegFilm(fake, tmp_path / "a.mp4", 10.0, 4, QSize(24, 13)))

    assert sorted(cells) == [0, 1, 2, 3]
    assert cells[0].pixelColor(0, 0).red() == 255
    assert ended == [True]


def test_one_that_cannot_be_started_ends_quietly(qapp, tmp_path):  # noqa: F811
    film = FfmpegFilm(str(tmp_path / "none"), tmp_path / "a.mp4", 10.0, 4, QSize(24, 13))
    cells, ended = _wait_for(film)

    assert not cells
    assert ended


def test_a_long_recording_is_not_decoded_up_to_each_picture(qapp, fake, tmp_path):  # noqa: F811
    short = FfmpegFilm(fake, tmp_path / "a.mp4", 24.0, 16, QSize(24, 13))
    long = FfmpegFilm(fake, tmp_path / "a.mp4", 240.0, 16, QSize(24, 13))

    assert "-noaccurate_seek" not in short._arguments(3)
    assert "-noaccurate_seek" in long._arguments(3)
    assert long._arguments(0)[long._arguments(0).index("-ss") + 1] == "7.500"
    short.drop()
    long.drop()


def test_the_window_hears_of_all_of_it_at_once(qapp, fake, tmp_path):  # noqa: F811
    film = FfmpegFilm(fake, tmp_path / "a.mp4", 10.0, 6, QSize(24, 13))
    turns = []
    film.cell_ready.connect(lambda *_: turns.append(turn))

    turn, until = 0, time.monotonic() + 20
    while len(turns) < 6 and time.monotonic() < until:
        turn += 1
        QApplication.processEvents()
        time.sleep(0.005)

    assert len(turns) == 6 and len(set(turns)) == 1


def test_one_that_is_over_can_still_be_dropped(qapp, fake, tmp_path):  # noqa: F811
    film = FfmpegFilm(fake, tmp_path / "a.mp4", 10.0, 2, QSize(24, 13))
    _wait_for(film)
    until = time.monotonic() + 1
    while time.monotonic() < until:
        QApplication.processEvents()

    film.drop()
