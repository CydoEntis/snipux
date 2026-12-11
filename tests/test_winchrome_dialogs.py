"""A question box is readable whatever Qt style the desktop chose."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QMessageBox

from snipux.design import tokens
from snipux.winchrome import dialogs


def _lightest(box: QMessageBox) -> int:
    image = box.grab().toImage()
    return max(
        QColor(image.pixel(x, y)).lightness()
        for y in range(0, image.height(), 2)
        for x in range(0, image.width(), 2)
    )


def test_the_words_are_lighter_than_the_box():
    qapp = QApplication.instance() or QApplication([])
    qapp.setStyleSheet("")
    dialogs.style_message_boxes(qapp)
    try:
        box = QMessageBox(
            QMessageBox.Icon.NoIcon, "Discard changes?", "Discard these edits?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        box.show()
        corner = QColor(box.grab().toImage().pixel(3, 3)).lightness()

        # Dark box, with something light on it to read.
        assert corner < 80
        assert _lightest(box) > 150
    finally:
        qapp.setStyleSheet("")


def test_it_names_the_window_colours():
    sheet = dialogs.stylesheet()

    assert tokens.Win.WINDOW_BG in sheet
    assert tokens.Win.TEXT_PRIMARY in sheet
