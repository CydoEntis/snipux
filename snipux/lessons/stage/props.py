"""The real bars and menus a lesson shows, each as a `Prop`.

Every word on them is the app's own, so they are already translated.
"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from snipux.annotaterail.buttons import PrimaryAction
from snipux.annotaterail.menus import FinishMenu, MoreMenu
from snipux.annotaterail.rail import AnnotateRail
from snipux.chooser.capturemenu import CaptureMenu
from snipux.chooser.choices import Choices
from snipux.chooser.topbar import ChooserRow
from snipux.design import tokens
from snipux.flowbars import ReplayBar
from snipux.flowbars.recordingbar import RecordingBar
from snipux.flowbars.scrollingbar import ScrollingBar
from snipux.i18n import ntr, tr
from snipux.rail import Menu
from snipux.recordrail.rail import RecordRail

from .shot import Prop, shot

_MENU_W = 220
# A submenu's mark, where the real tray menu has the desktop's own arrow.
_SUBMENU = "›"


def rail(tool: str = "", *, armed: bool = True) -> Prop:
    """The annotate rail with `tool` on show, and armed if `armed`."""
    bar = AnnotateRail()
    if tool:
        bar.select_tool(tool)
        if not armed:
            bar.select_tool("select")
    action = bar.findChild(PrimaryAction)
    targets: dict[str, QWidget] = {
        "copy": action.button, "finish": bar.button("finish"), "more": bar.button("more"),
    }
    if tool:
        targets["tool"] = bar.button_for_tool(tool)
    return shot(bar, targets)


def chooser(kind: str = "stills", *, hiding: bool = False) -> Prop:
    row = ChooserRow()
    row.show_choices(kind, "region", "Region", tokens.DELAY_DEFAULT)
    row.show_hide_sensitive(hiding, tr("Hide sensitive"), None)
    return shot(row, {
        "stills": row.stills, "record": row.record, "area": row.area, "hide": row.hide_button,
    })


def capture_menu() -> Prop:
    menu = CaptureMenu(Choices())
    for row in menu.rows.values():
        # Greyed where this machine cannot do a mode; the lesson's can.
        row.setEnabled(True)
    return shot(menu, {"scroll": menu.rows[tokens.SCROLL_MODE]})


def finish_menu() -> Prop:
    menu = FinishMenu()
    menu.prepare("Copy", "")
    return shot(menu, {name.lower(): row for name, row in menu.rows.items()})


def more_menu() -> Prop:
    menu = MoreMenu()
    return shot(menu, {"sensitive": menu.sensitive_row})


def tray_menu() -> Prop:
    """The tray menu's rows, as the tray has them."""
    menu = Menu(None, min_width=_MENU_W)
    rows = {
        "snip": menu.add_row(tr("Snip")),
        "tools": menu.add_row(tr("Tools"), key=_SUBMENU),
        "replay": menu.add_row(tr("Instant replay"), key=_SUBMENU),
        "recents": menu.add_row(tr("Show recents")),
        "editor": menu.add_row(tr("Open editor")),
        "settings": menu.add_row(tr("Settings...")),
        "help": menu.add_row(tr("Help"), key=_SUBMENU),
    }
    menu.fit()
    return shot(menu, rows)


def tools_menu() -> Prop:
    menu = Menu(None, min_width=_MENU_W)
    rows = {
        "text": menu.add_row(tr("Copy text from the screen")),
        "measure": menu.add_row(tr("Screen ruler")),
        "steps": menu.add_row(tr("Make a how-to guide")),
        "draw": menu.add_row(tr("Draw on the live screen")),
    }
    menu.fit()
    return shot(menu, rows)


def record_rail() -> Prop:
    bar = RecordRail()
    return shot(bar, {"record": bar.record})


def recording_bar() -> Prop:
    bar = RecordingBar()
    bar.set_live("0:07")
    return shot(bar, {"stop": bar.stop_button, "pause": bar.pause_button})


def scrolling_bar() -> Prop:
    words = ntr("Scroll down · {n} screen", "Scroll down · {n} screens", 2)
    bar = ScrollingBar([words])
    bar.say(words)
    return shot(bar, {"done": bar.layout().itemAt(0).widget()})


def replay_bar() -> Prop:
    lengths = [
        (60, tr("{n} min", n=1)), (180, tr("{n} min", n=3)),
        (300, tr("All ({length})", length="5:00")),
    ]
    bar = ReplayBar(lengths)
    bar.show_length(300)
    bar.show_window(False)
    return shot(bar, {"save": bar.save_button})
