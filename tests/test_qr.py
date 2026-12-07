"""Reading QR codes off a picture of a screen."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from qr_encoder import check_bytes, drawn, encoded
from snipux import qr
from snipux.qr import codewords
from snipux.qr.blocks import blocks
from snipux.qr.message import Unreadable, message_in
from snipux.qr.reedsolomon import mended

LINK = "https://example.com/a?b=ünï"


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


class TestTheStandard:
    """Against what it, and the worked examples of it, say."""

    @pytest.mark.parametrize("version, data", [
        (1, (19, 16, 13, 9)), (7, (156, 124, 88, 66)), (10, (274, 216, 154, 122)),
        (15, (523, 415, 295, 223)), (20, (861, 669, 485, 385)),
        (23, (1094, 860, 614, 464)), (30, (1735, 1373, 985, 745)),
        (35, (2306, 1812, 1286, 986)),
        (27, (1468, 1128, 808, 628)), (40, (2956, 2334, 1666, 1276)),
    ])
    def test_how_much_each_version_holds(self, version, data):
        held = [sum(shape[0] for shape in blocks(version, level)) for level in "LMQH"]

        assert tuple(held) == data

    def test_how_one_is_divided(self):
        assert blocks(5, "Q") == [(15, 18), (15, 18), (16, 18), (16, 18)]

    def test_a_format(self):
        assert f"{codewords._encoded(0b01000):015b}" == "111011111000100"

    def test_a_code_worked_by_hand(self):
        data = bytes([32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17])
        check = bytes([196, 35, 39, 119, 235, 215, 231, 226, 93, 23])

        assert check_bytes(data, 10) == check
        assert mended(data + check, 10) == data + check
        assert message_in(data, 1) == "HELLO WORLD"


class TestMending:
    BLOCK = bytes(range(40)) + check_bytes(bytes(range(40)), 10)

    @pytest.mark.parametrize("wrong", [(0,), (49,), (3, 17), (0, 12, 25, 40, 49)])
    def test_as_many_as_it_can_spare(self, wrong):
        hurt = bytearray(self.BLOCK)
        for place in wrong:
            hurt[place] ^= 0x5A

        assert mended(hurt, 10) == self.BLOCK

    def test_more_than_that(self):
        hurt = bytearray(self.BLOCK)
        for place in range(0, 40, 4):
            hurt[place] ^= place + 1

        with pytest.raises(Unreadable):
            mended(hurt, 10)


class TestMessages:
    @staticmethod
    def data(bits: str) -> bytes:
        bits += "0" * (-len(bits) % 8)
        return bytes(int(bits[at : at + 8], 2) for at in range(0, len(bits), 8))

    @pytest.mark.parametrize("bits, said", [
        ("0001" + f"{8:010b}" + f"{12:010b}{345:010b}{67:07b}" + "0000", "01234567"),
        ("0001" + f"{1:010b}" + f"{7:04b}", "7"),
        ("0010" + f"{5:09b}" + f"{10 * 45 + 12:011b}{36 * 45 + 1:011b}{43:06b}", "AC 1/"),
        ("0111" + f"{26:08b}" + "0100" + f"{2:08b}" + f"{0xC3:08b}{0xA9:08b}", "é"),
        ("0100" + f"{1:08b}" + f"{0xE9:08b}", "é"),
        ("1000" + f"{1:08b}" + f"{0xD9F:013b}", "点"),
        ("0000", ""),
    ])
    def test_each_way_of_writing(self, bits, said):
        assert message_in(self.data(bits), 1) == said

    @pytest.mark.parametrize("bits", ["0100" + f"{200:08b}", "1111" + "0" * 12])
    def test_nonsense(self, bits):
        with pytest.raises(Unreadable):
            message_in(self.data(bits), 1)


class TestReading:
    @pytest.mark.parametrize("version", [2, 6, 7, 10, 14, 27, 32])
    @pytest.mark.parametrize("level", "LH")
    def test_it_says_what_it_was_made_to(self, version, level):
        room = sum(data for data, _check in blocks(version, level)) - 4
        text = ("snipux " * 300)[:room]

        assert qr.read_all(drawn(encoded(text, version, level), 3)) == [text]

    @pytest.mark.parametrize("mask", range(8))
    def test_whatever_it_is_masked_by(self, mask):
        assert qr.read_all(drawn(encoded(LINK, 3, mask=mask), 4)) == [LINK]

    @pytest.mark.parametrize("look", [
        {"scale": 2}, {"scale": 4.3}, {"scale": 12}, {"scale": 6, "turned": 90},
        {"scale": 6, "turned": 180}, {"scale": 8, "turned": 20},
        {"scale": 5, "dark": "#f0f0f0", "light": "#202020"},
        {"scale": 5, "dark": "#8a4b00", "light": "#ffe8c0"},
        {"scale": 8, "logo": 40},
    ])
    def test_however_it_looks(self, look):
        assert qr.read_all(drawn(encoded(LINK, 4, "H"), **look)) == [LINK]

    def test_several(self):
        page = QImage(700, 340, QImage.Format.Format_RGB32)
        page.fill(QColor("white"))
        painter = QPainter(page)
        painter.drawImage(10, 10, drawn(encoded("one", 2), 6))
        painter.drawImage(350, 10, drawn(encoded("two", 2), 6))
        painter.end()

        assert sorted(qr.read_all(page)) == ["one", "two"]

    def test_one_in_a_page_of_text(self):
        page = QImage(1200, 800, QImage.Format.Format_RGB32)
        page.fill(QColor("white"))
        painter = QPainter(page)
        for y in range(0, 800, 18):
            painter.drawText(4, y, "the quick brown fox " * 12)
        painter.drawImage(500, 200, drawn(encoded(LINK, 3), 5))
        painter.end()

        assert qr.read_all(page) == [LINK]

    def test_none(self):
        page = QImage(300, 200, QImage.Format.Format_RGB32)
        page.fill(QColor("#336699"))

        assert qr.read_all(page) == []

    def test_a_picture_bigger_than_a_screen(self):
        assert qr.read_all(drawn(encoded(LINK, 3), 60)) == [LINK]
