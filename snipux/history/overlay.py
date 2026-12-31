"""The recents' window: it holds one view of them, the preview over it, and
what floats on both."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

import shiboken6
from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent, QPainter, QRegion
from PySide6.QtWidgets import QStackedLayout, QWidget

from .. import output, platform
from ..i18n import tr
from . import keys
from .actions import Action, actions_for
from .browsing import Browsing
from .card import Context
from .chrome import Chrome
from .dragging import drag_out
from .entries import Entry, as_listed, is_recording
from .grid import Grid
from .line import Line
from .loading import Thumbnails
from .making import Making
from .metrics import PREVIEW_ALPHA, SCRIM
from .rail import Rail
from .search import WordIndex
from .showing import is_left_of, screen_in_use, show_over
from .stack import Stack
from .viewer import Viewer
from .views import VIEWS, other_view

_UNDO_MS = 4000
# By when it is gone, whatever became of the page. Well over the 260 it
# takes: a slow machine is late to begin.
_ROLLED_UP_MS = 1000


class RecentsOverlay(QWidget):
    """Closes on Escape, its x, a click beside the cards, or when another
    window takes the keyboard. `style` is one of `tokens.RECENTS_STYLES`: the
    view it opens in."""

    acted = Signal(object, object)      # an Action, an Entry
    joined = Signal(object, QImage)     # Action.COPY or Action.EDIT
    compared = Signal(object, QImage)   # Action.COPY or Action.EDIT
    undo_asked = Signal()

    def __init__(
        self,
        copied: list[output.CopiedItem],
        saved: list[Path],
        style: str = "clothesline",
        words: WordIndex | None = None,
        *,
        pinned: list[Entry] | None = None,
        details: Mapping[Path, tuple[str, str]] | None = None,
    ):
        super().__init__(None, Qt.WindowType.Tool
                         | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setWindowTitle(tr("Snipux history"))
        # Before the native window exists. Only where a desktop would
        # otherwise grow it into place over what it covers.
        platform.current.skip_map_animation(self)
        # Only close on losing the keyboard once it has actually been here:
        # the deactivation before the first activation is the tray's own, not
        # the user leaving.
        self._was_active = False
        self._is_aside = False
        self.view = self._opened_as = style
        # Which side a stack goes against.
        self._stack_on_left = False
        self.browsing = Browsing(words or WordIndex(None, self), self)
        self.browsing.changed.connect(self._on_searched)
        self._build()
        self.refresh(copied, saved, pinned, details)

    def _build(self) -> None:
        self.thumbnails = Thumbnails(self)
        self.thumbnails.ready.connect(self._on_thumbnail)
        self.thumbnails.timed.connect(self._on_timed)
        self.chrome = Chrome(self)
        self.search, self.bar = self.chrome.search, self.chrome.bar
        self.topbar, self.toast = self.chrome.topbar, self.chrome.toast
        self.search.wanted.connect(self.browsing.search)
        self.search.left.connect(self._to_the_cards)
        self.topbar.view_chosen.connect(self.show_view)
        self.topbar.close_asked.connect(self.roll_up)
        self.toast.undo_asked.connect(self.undo_asked)
        self._pages = QStackedLayout(self)
        self.rail = self._make_view(self.view)
        self._pages.addWidget(self.rail)
        self.making = Making(self._pages, self.bar, self)
        self.making.changed.connect(self._show_picked)
        self.making.switched.connect(self._on_page)
        self.combining, self.comparing = self.making.combining, self.making.comparing
        self.combining.acted.connect(self.joined)
        self.comparing.acted.connect(self.compared)
        self.viewer = Viewer(self)
        self.viewer.acted.connect(self.acted)
        self.viewer.stepped.connect(self.step)
        self.viewer.closed.connect(self.back)
        self.chrome.attach(self.rail, self.view)

    # -- the view ----------------------------------------------------------

    def _make_view(self, view: str) -> Rail:
        context = Context(self.browsing.catalog, self.thumbnails, platform.current.can_pin())
        rail = VIEWS[view](context, self)
        rail.opened.connect(self.look_at)
        rail.clicked.connect(self._on_card_clicked)
        rail.acted.connect(self.acted)
        rail.dragged.connect(self._drag_out)
        rail.picked.connect(self.toggle_pick)
        rail.scrolled.connect(self._show_count)
        if isinstance(rail, Grid):
            rail.filtered.connect(self._on_searched)
        return rail

    def switch_view(self) -> None:
        self.show_view(other_view(self.view, self._opened_as))

    def show_view(self, view: str) -> None:
        """In place: the same search, the same one selected."""
        if view == self.view:
            return
        old, selected = self.rail, self.rail.selected
        self.view = view
        self.rail = self._make_view(view)
        self.rail.selected = selected
        self._pages.insertWidget(0, self.rail)
        self._pages.setCurrentIndex(0)
        self.rail.setGeometry(self.contentsRect())
        platform.current.set_blur_behind(self, self.rail.BLURS_BEHIND)
        # Before the old one goes: a stack holds the search box.
        self.chrome.attach(self.rail, view)
        self._pages.removeWidget(old)
        old.hide()
        old.deleteLater()
        self._place_stack()
        self._show_matching(falls=False)
        self.chrome.place()
        self.viewer.raise_()
        self.rail.reveal_selected()
        self.setFocus()
        self.update()

    def _place_stack(self) -> None:
        if isinstance(self.rail, Stack):
            self.rail.keep_to(None, on_left=self._stack_on_left)

    # -- what there is -----------------------------------------------------

    def refresh(
        self,
        copied: list[output.CopiedItem],
        saved: list[Path],
        pinned: list[Entry] | None = None,
        details: Mapping[Path, tuple[str, str]] | None = None,
        *,
        falls: bool = False,
    ) -> None:
        """`falls`: something was thrown away, and is seen to go."""
        place = self._place()
        self.browsing.fill(copied, saved, pinned or [], details or {})
        self.making.keep_only(self.browsing.all)
        selected = as_listed(self.rail.selected, self.browsing.all)
        # Its file is newer than it was, and so may be elsewhere among them.
        has_moved = selected != self.rail.selected
        self.rail.selected = selected
        self._show_matching(falls=falls)
        if has_moved:
            self.rail.reveal_selected()
        if place is not None:
            self._after_looking_at(place)

    def _after_looking_at(self, place: int) -> None:
        """What was being looked at may be gone: then it is the next one along."""
        shown = self.rail.entries
        looked_at = as_listed(self.viewer.entry, shown)
        if not shown:
            self.back()
        elif looked_at not in shown:
            self.look_at(shown[min(place, len(shown) - 1)])
        else:
            self.look_at(looked_at)

    def _show_matching(self, *, falls: bool) -> None:
        found = self.browsing.found()
        if isinstance(self.rail, Grid):
            self.rail.chips.show_counts(self.browsing.counts(found))
            found = self.browsing.filtered(found, self.rail.chips.filter)
        self.rail.empty = self.browsing.said_of_nothing()
        self.rail.hang(found, falls=falls)
        self.rail.update()
        self._show_count()

    def _on_searched(self) -> None:
        self._show_matching(falls=False)

    def _show_count(self) -> None:
        if hasattr(self, "rail"):
            self.topbar.show_count(self.rail.count_text())

    def _to_the_cards(self) -> None:
        """Done typing: the first of what was found has the keys."""
        self.setFocus()
        if self.rail.cards:
            self.rail.select(self.rail.cards[0].entry)

    def select(self, entry: Entry) -> None:
        self.rail.select(as_listed(entry, self.browsing.all))

    def say(self, text: str, *, undo: bool = False) -> None:
        self.toast.say(text, undo_ms=_UNDO_MS if undo else 0)

    def _on_thumbnail(self) -> None:
        self.rail.repaint_cards()
        if self.is_looking and is_recording(self.viewer.entry):
            self.look_at(self.viewer.entry)

    def _on_timed(self, path: Path, milliseconds: int) -> None:
        self.browsing.catalog.note_duration(path, milliseconds)
        self.rail.repaint_cards()

    # -- picking some ------------------------------------------------------

    def toggle_pick(self, entry: Entry) -> None:
        self.making.toggle(entry)

    def pick_current(self) -> None:
        entry = self._current()
        if entry is not None and self.is_browsing:
            self.making.toggle(entry)

    def _show_picked(self) -> None:
        picks = self.making.picked.entries
        self.rail.show_picked(picks)
        self.chrome.show_picked(len(picks))

    def _on_card_clicked(self, _entry: Entry) -> None:
        self.setFocus()
        if self.making.picked.entries:
            self.making.clear()

    def _on_page(self) -> None:
        self.chrome.show(not self.making.is_up)
        self.setFocus()
        self.update()

    # -- looking at one ----------------------------------------------------

    @property
    def is_looking(self) -> bool:
        return not self.viewer.isHidden()

    @property
    def is_browsing(self) -> bool:
        """The cards are what is in front."""
        return not self.is_looking and not self.making.is_up

    def look_at(self, entry: Entry) -> None:
        shown = self.rail.entries
        place = shown.index(entry)
        self.rail.select(entry)
        self.viewer.setGeometry(self.contentsRect())
        self.viewer.look_at(
            entry, self.browsing.catalog,
            before=place > 0, after=place < len(shown) - 1,
            can_float=platform.current.can_pin(),
        )
        self.setFocus()

    def toggle_preview(self) -> None:
        if self.is_looking:
            self.back()
        elif self._current() is not None:
            self.look_at(self._current())

    def back(self) -> None:
        if self.is_looking:
            self.viewer.hide()
        elif self.making.is_up:
            self.making.back()
        self.setFocus()
        self.update()

    def _place(self) -> int | None:
        if not self.is_looking or self.viewer.entry not in self.rail.entries:
            return None
        return self.rail.entries.index(self.viewer.entry)

    # -- the keys' doings --------------------------------------------------

    def step(self, by: int) -> None:
        if self.making.is_up:
            return
        place = self._place()
        if place is None:
            self.rail.step(by)
        elif 0 <= place + by < len(self.rail.entries):
            self.look_at(self.rail.entries[place + by])

    def step_row(self, by: int) -> None:
        if self.is_browsing:
            self.rail.step_row(by)
        else:
            self.step(by)

    def _current(self) -> Entry | None:
        if self.making.is_up:
            return None
        return self.viewer.entry if self.is_looking else self.rail.current()

    def act(self, action: Action) -> None:
        """Ask for `action` on the one selected, if it can be done with it."""
        entry = self._current()
        if entry is not None and action in actions_for(entry, can_float=platform.current.can_pin()):
            self.acted.emit(action, entry)

    def copy(self) -> None:
        if self.making.is_up:
            self.making.copy()
        else:
            self.act(Action.COPY)

    def leave(self) -> None:
        """One step back: the preview, the picks, the search, then all of it."""
        if self.is_looking or self.making.is_up:
            self.back()
        elif self.making.picked.entries:
            self.making.clear()
        elif self.search.text():
            self.search.clear()
            self.setFocus()
        else:
            self.roll_up()

    def roll_up(self) -> None:
        """Close it as it came. At once where nothing draws that, and for
        whoever cannot wait: something else is opening."""
        skin = getattr(self, "entis", None)
        if not isinstance(self.rail, Line) or skin is None or not skin.is_drawing:
            self.close()
        elif not self.rail.is_leaving:
            self.rail.is_leaving = True
            self.rail.left.connect(self.close)
            QTimer.singleShot(_ROLLED_UP_MS, self, self.close)
            skin.refresh()

    # -- dragging one out --------------------------------------------------

    def _drag_out(self, entry: Entry) -> None:
        """Out of the way while it goes, so that what is underneath can be
        dropped on; gone once it is, and back if nothing took it."""
        self._step_aside(True)
        taken = drag_out(entry, self)
        self._step_aside(False)
        if taken:
            self.close()
        else:
            self.activateWindow()

    def _step_aside(self, aside: bool) -> None:
        # Still there, and not hidden: a drag ends with the window it came
        # from on some desktops. A mask is what neither shows nor takes the
        # mouse on all of them, and it cannot be empty.
        self._is_aside = aside
        self.rail.setVisible(not aside)
        self.chrome.show(not aside)
        if aside:
            self.setMask(QRegion(0, 0, 1, 1))
        else:
            self.clearMask()
        self.update()

    # -- on screen ----------------------------------------------------------

    def show_over_active_screen(self, tray: QRect = QRect()) -> None:
        """`tray` is where the tray icon is, where that is known. Logical,
        virtual-desktop coordinates."""
        screen = screen_in_use()
        if screen is not None:
            # The window covers the screen, and the desktop's own bar is
            # drawn over it: everything keeps clear of that.
            self.setContentsMargins(platform.current.reserved_margins(screen))
            self._stack_on_left = is_left_of(tray, screen.geometry())
        self._place_stack()
        self.rail.drop_in()
        show_over(self, screen, blurred=self.rail.BLURS_BEHIND)
        self.setFocus()
        self.rail.reveal_selected()

    def is_gone(self) -> bool:
        """Whether Qt has deleted it. For whoever keeps it to ask when
        `destroyed` says one went, which need not be the one it still has.

        Asked from a bound method, never known from a lambda holding this:
        when both are garbage together Python clears the lambda's variables
        first, `destroyed` then calls it, and that is fatal.
        """
        return not shiboken6.isValid(self)

    # -- events ------------------------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not keys.pressed(self, event):
            super().keyPressEvent(event)

    def focusNextPrevChild(self, forward: bool) -> bool:
        self.step(1 if forward else -1)
        return True

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        # On the release: a press that closed this would leave its release to
        # whatever is underneath.
        event.accept()
        self.leave()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._pages.setGeometry(self.contentsRect())
        self.viewer.setGeometry(self.contentsRect())
        self.chrome.place()
        self._show_count()

    def changeEvent(self, event) -> None:
        if event.type() == event.Type.ActivationChange:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active and not self._is_aside:
                self.roll_up()
        super().changeEvent(event)

    def closeEvent(self, event) -> None:
        if self._is_aside:
            # The drag is from this window, and would be left with none.
            event.ignore()
            return
        self.thumbnails.stop()
        self.browsing.stop()
        self.comparing.stop()
        super().closeEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        scrim = QColor(SCRIM)
        scrim.setAlphaF(self._darkness())
        painter.fillRect(self.rect(), scrim)
        painter.end()

    def _darkness(self) -> float:
        if self._is_aside:
            return 0.0
        return PREVIEW_ALPHA if self.making.is_up else self.rail.SCRIM_ALPHA
