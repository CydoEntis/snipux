"""The recents read into nodes for the page, and its answers done to them."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from snipux import output
from snipux.app.resident import ensure_qapplication
from snipux.history import RecentsOverlay
from snipux.history.actions import Action
from snipux.webui.mirror import Mirror


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return ensure_qapplication()


def _picture(minutes: int, colour: str = "#336699") -> output.CopiedItem:
    image = QImage(320, 200, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    return output.CopiedItem("image", image, datetime.now() - timedelta(minutes=minutes))


def _words(text: str) -> output.CopiedItem:
    return output.CopiedItem("text", text, datetime.now())


@pytest.fixture
def put_up():
    made = []

    def _put_up(view: str, items=None) -> tuple[RecentsOverlay, Mirror]:
        items = items or [_words("the door code"), *(_picture(n) for n in range(1, 100))]
        overlay = RecentsOverlay(items, [], view)
        overlay.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        overlay.setGeometry(0, 0, 1440, 900)
        overlay.show()
        made.append(overlay)
        return overlay, Mirror(overlay)

    yield _put_up
    for overlay in made:
        overlay.close()
        overlay.deleteLater()


def _pictured(mirror: Mirror) -> dict:
    """The rail once its thumbnails are read, which another thread does."""
    for _turn in range(200):
        rail = mirror.describe()["rail"]
        if rail["cards"][1]["picture"]:
            break
        QTest.qWait(10)
    return rail


class _Drawn:
    is_drawing = True

    def refresh(self) -> None:
        pass


class TestGoingAway:
    def test_the_line_is_rolled_up_before_it_closes(self, put_up):
        overlay, mirror = put_up("clothesline")
        overlay.entis = _Drawn()

        overlay.leave()

        rail = mirror.describe()["rail"]
        assert (overlay.isVisible(), rail["leaving"]) == (True, True)
        mirror.act(rail["id"], "left", None)
        assert not overlay.isVisible()

    def test_a_page_that_never_answers_does_not_keep_it_up(self, put_up):
        overlay, _mirror = put_up("clothesline")
        overlay.entis = _Drawn()

        overlay.leave()
        QTest.qWait(1300)

        assert not overlay.isVisible()

    def test_the_grid_closes_at_once(self, put_up):
        overlay, _mirror = put_up("grid")
        overlay.entis = _Drawn()

        overlay.leave()

        assert not overlay.isVisible()


class TestTheCards:
    @pytest.mark.parametrize(
        ("view", "kind"),
        [("clothesline", "recentsLine"), ("grid", "recentsGrid"), ("stack", "recentsStack")],
    )
    def test_only_those_near_have_their_picture_sent(self, put_up, view, kind):
        _overlay, mirror = put_up(view)

        rail = _pictured(mirror)

        assert rail["kind"] == kind
        cards = rail["cards"]
        assert cards[0]["words"] == "the door code"
        assert cards[1]["picture"] and cards[-1]["picture"] is None

    def test_one_that_was_seen_keeps_its_picture(self, put_up):
        overlay, mirror = put_up("clothesline")
        before = _pictured(mirror)["cards"][1]["picture"]
        assert before
        mirror.pictures.take_fresh()

        mirror.act(mirror.describe()["rail"]["id"], "first", 30)

        assert overlay.rail.first == 30
        assert mirror.describe()["rail"]["cards"][1]["picture"] == before
        assert before not in mirror.pictures.take_fresh()

    def test_a_press_selects_and_a_double_one_looks(self, put_up):
        overlay, mirror = put_up("grid")
        card = mirror.describe()["rail"]["cards"][3]

        mirror.act(card["id"], "press", None)
        assert mirror.describe()["rail"]["cards"][3]["on"]

        mirror.act(card["id"], "open", None)
        assert mirror.describe()["looking"]["key"] == card["key"]

    def test_an_action_is_asked_for_on_its_own_card(self, put_up):
        overlay, mirror = put_up("clothesline")
        asked = []
        overlay.acted.connect(lambda action, entry: asked.append((action, entry)))
        card = mirror.describe()["rail"]["cards"][2]

        mirror.act(card["id"], "act", Action.COPY.value)

        assert asked == [(Action.COPY, overlay.rail.entries[2])]

    @pytest.mark.parametrize("view", ["clothesline", "grid"])
    def test_the_first_button_on_a_card_opens_it_large(self, put_up, view):
        _overlay, mirror = put_up(view)
        card = mirror.describe()["rail"]["cards"][1]

        mirror.act(card["id"], "act", card["actions"][0])

        assert mirror.describe()["looking"]["key"] == card["key"]

    def test_a_pull_starts_a_real_drag_and_nothing_is_in_its_way(self, put_up, monkeypatch):
        overlay, mirror = put_up("clothesline")
        seen = []

        def drag_out(entry, _source) -> bool:
            seen.append((entry, mirror.describe()))
            return False

        monkeypatch.setattr("snipux.history.overlay.drag_out", drag_out)
        card = mirror.describe()["rail"]["cards"][1]

        mirror.act(card["id"], "drag", None)

        [(entry, during)] = seen
        assert entry == overlay.rail.entries[1]
        assert during["aside"]
        assert not mirror.describe().get("aside")


class TestWhatFloats:
    def test_every_widget_is_left_to_the_page(self, put_up):
        overlay, mirror = put_up("grid")
        mirror.describe()

        direct = overlay.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
        assert mirror.covered
        assert set(direct) <= set(mirror.unseen)

    def test_the_search_is_written_by_the_window(self, put_up):
        overlay, mirror = put_up("grid")
        search = mirror.describe()["top"]["search"]

        mirror.act(search["id"], "write", 0)
        overlay.search.begin("d")

        search = mirror.describe()["top"]["search"]
        assert (search["value"], search["at"]) == ("d", 1)
        mirror.act(search["id"], "clear", None)
        assert mirror.describe()["top"]["search"]["value"] == ""

    def test_a_view_and_a_filter_are_picked(self, put_up):
        overlay, mirror = put_up("clothesline")
        mirror.act(mirror.describe()["top"]["id"], "view", "grid")
        rail = mirror.describe()["rail"]
        assert (overlay.view, rail["kind"]) == ("grid", "recentsGrid")

        mirror.act(rail["id"], "filter", "pinned")

        assert mirror.describe()["rail"]["cards"] == []
        assert mirror.describe()["rail"]["empty"]

    def test_the_grid_scrolls_to_where_the_page_is(self, put_up):
        overlay, mirror = put_up("grid")
        mirror.act(mirror.describe()["rail"]["id"], "scroll", 300)

        assert overlay.rail.offset == mirror.describe()["rail"]["offset"] == 300

    def test_what_was_done_can_be_undone(self, put_up):
        overlay, mirror = put_up("clothesline")
        undone = []
        overlay.undo_asked.connect(lambda: undone.append(True))
        overlay.say("Deleted", undo=True)
        toast = mirror.describe()["toast"]

        mirror.act(toast["undo"]["id"], "press", None)

        assert toast["text"] == "Deleted"
        assert undone

    def test_a_press_beside_steps_back_once(self, put_up):
        overlay, mirror = put_up("clothesline")
        overlay.toggle_pick(overlay.rail.entries[1])
        root = mirror.describe()
        assert root["picked"]["count"] == 1

        mirror.act(root["id"], "leave", None)

        assert mirror.describe()["picked"] is None
        assert overlay.isVisible()


class TestLookingAndMaking:
    def test_the_viewer_goes_along_and_closes(self, put_up):
        overlay, mirror = put_up("clothesline")
        overlay.look_at(overlay.rail.entries[1])
        first = mirror.describe()["looking"]
        ratio = overlay.devicePixelRatioF()
        assert first["size"] == [round(320 / ratio), round(200 / ratio)]

        mirror.act(first["after"]["id"], "press", None)
        assert mirror.describe()["looking"]["place"] == 2

        mirror.act(first["close"]["id"], "press", None)
        assert mirror.describe()["looking"] is None

    def test_words_are_shown_whole(self, put_up):
        overlay, mirror = put_up("clothesline", [_words("a" * 2000)])
        overlay.look_at(overlay.rail.entries[0])

        root = mirror.describe()

        assert len(root["looking"]["words"]) == 2000
        assert len(root["rail"]["cards"][0]["words"]) < 1000

    def test_joined_ones_are_where_the_picture_has_them(self, put_up):
        overlay, mirror = put_up("clothesline")
        for entry in overlay.rail.entries[1:3]:
            overlay.toggle_pick(entry)
        overlay.making.join()
        page = mirror.describe()["making"]
        assert page["kind"] == "recentsCombine"
        assert page["pieces"][0]["box"][0] < page["pieces"][1]["box"][0]

        mirror.act(page["ways"][1]["id"], "press", None)

        stacked = mirror.describe()["making"]
        assert stacked["stacked"]
        assert stacked["pieces"][0]["box"][1] < stacked["pieces"][1]["box"][1]

    def test_two_are_compared(self, put_up):
        overlay, mirror = put_up("clothesline", [_picture(1), _picture(2, "#aa3300")])
        for entry in overlay.rail.entries:
            overlay.toggle_pick(entry)
        overlay.making.compare()

        page = mirror.describe()["making"]

        assert page["kind"] == "recentsCompare"
        mirror.act(page["back"]["id"], "press", None)
        QApplication.processEvents()
        assert mirror.describe()["making"] is None
