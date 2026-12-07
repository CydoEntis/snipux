"""German and French run about a third longer than English: the settings, the
tour, the bars, their menus and both editors must still show all of it.

Japanese and Chinese are left out on purpose: how wide their text is depends
on which CJK font a machine has, and a build machine may have none.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from tests import fits


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("language", ["de", "fr", "es", "pt_BR"])
def test_everything_fits_in_a_longer_language(language):
    result = subprocess.run(
        [sys.executable, "-m", "tests.fits", language],
        cwd=fits.ROOT, capture_output=True, text=True, timeout=120, env=dict(os.environ),
    )

    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.splitlines() == []


class TestTheMeasurement:
    """It would see text that does not fit, were there any."""

    def test_a_label_too_narrow_for_its_text(self, qapp):
        top = QWidget()
        label = QLabel("Die Aufnahme wurde in die Zwischenablage kopiert", top)
        label.setFixedWidth(40)

        assert len(list(fits._problems(top, "here"))) == 1

    def test_a_button_too_narrow_for_its_text(self, qapp):
        top = QWidget()
        button = QPushButton("Im Ordner anzeigen", top)
        button.setFixedWidth(30)

        assert len(list(fits._problems(top, "here"))) == 1

    def test_text_with_room_is_fine(self, qapp):
        top = QWidget()
        QLabel("OK", top).setFixedWidth(200)

        assert list(fits._problems(top, "here")) == []
