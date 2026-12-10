"""The rail down the left of Settings."""

from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import design
from ..design import tokens
from ..i18n import tr
from ..winchrome import SecondaryButton, ui_font


class NavRow(QPushButton):
    def __init__(self, icon_name: str, label: str, parent=None):
        super().__init__(label, parent)
        metric = tokens.WinMetric
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(ui_font(12.5, 500))
        self.setIcon(design.icon(icon_name, tokens.Win.ICON_IDLE))
        self.setIconSize(QSize(metric.NAV_ICON, metric.NAV_ICON))
        self._icon_name = icon_name
        self.toggled.connect(self._refresh)
        self._refresh(False)

    def _refresh(self, checked: bool) -> None:
        metric, win = tokens.WinMetric, tokens.Win
        self.setIcon(
            design.icon(self._icon_name, win.ICON_ACTIVE if checked else win.ICON_IDLE)
        )
        background = win.SELECTED_BG if checked else "transparent"
        colour = win.ICON_ACTIVE if checked else win.TEXT_MUTED
        self.setStyleSheet(
            f"QPushButton {{ text-align: left; background: {background};"
            f" color: {colour}; border: none;"
            f" border-radius: {metric.NAV_ROW_RADIUS}px;"
            f" padding: {metric.NAV_ROW_PAD[0]}px {metric.NAV_ROW_PAD[1]}px; }}"
            + f"QPushButton:focus {{ border: 1px solid {win.ICON_IDLE};"
            f" padding: {metric.NAV_ROW_PAD[0] - 1}px {metric.NAV_ROW_PAD[1] - 1}px; }}"
            + (
                ""
                if checked
                else f"QPushButton:hover {{ background: {win.ROW_HOVER}; }}"
            )
        )


def version_line() -> str:
    """`Snipux 0.8.2` for the nav rail's footer.

    Snipux's own version alone. It used to carry the Qt version and the
    session type after it, which read as noise to the person looking at it
    and made the one number that matters harder to find.

    `SNIPUX_DEMO=1` leaves the number out, so marketing screenshots do not
    date themselves. An environment variable rather than a flag the shot
    script sets, because the same switch then also covers a shot taken by
    hand of a real running snipux. Everything else a shot could date (paths,
    times) the script passes in itself, so this is the only check there is.
    """
    if os.environ.get("SNIPUX_DEMO") == "1":
        return "Snipux"
    from importlib.metadata import PackageNotFoundError, version as _version

    try:
        ours = _version("snipux")
    except PackageNotFoundError:
        ours = "dev"
    return f"Snipux {ours}"


class NavRail(QWidget):
    """A row for each page, the version, the tour and Report a problem."""

    pageChosen = Signal(int)
    reportRequested = Signal()
    tourRequested = Signal()

    def __init__(
        self, *, can_report: bool, can_tour: bool = False, parent: QWidget | None = None
    ):
        super().__init__(parent)
        metric, win = tokens.WinMetric, tokens.Win
        # Scoped to the rail itself. Unscoped, the border rule reached every
        # child without a sheet of its own, and the version label drew a
        # hairline down its own right edge, inside the rail.
        self.setObjectName("navRail")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            f"QWidget#navRail {{ background: {win.CHROME_BG};"
            f" border-right: 1px solid {win.SEPARATOR}; }}"
        )
        column = QVBoxLayout(self)
        column.setContentsMargins(
            metric.NAV_PAD[1], metric.NAV_PAD[0], metric.NAV_PAD[1], metric.NAV_PAD[0]
        )
        column.setSpacing(metric.NAV_ROW_GAP)
        self._add_pages(column)
        column.addStretch()
        self._add_footer(column, can_report, can_tour)
        # The design's width, unless a page's name needs more, as a longer
        # language's can.
        widest = max(button.sizeHint().width() for button in self.group.buttons())
        self.setFixedWidth(max(metric.NAV_W, widest + 2 * metric.NAV_PAD[1]))

    def _add_pages(self, column: QVBoxLayout) -> None:
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for index, (_id, icon_name, label) in enumerate(tokens.SETTINGS_NAV):
            # "&" in a button label is Qt's mnemonic marker: "Tray & startup"
            # renders as "Tray _startup" unless it is doubled.
            row = NavRow(icon_name, label.replace("&", "&&"))
            row.setAccessibleName(label)
            self.group.addButton(row, index)
            column.addWidget(row)
        self.group.idClicked.connect(self.pageChosen)

    def _add_footer(self, column: QVBoxLayout, can_report: bool, can_tour: bool) -> None:
        self.version_label = QLabel(version_line())
        self.version_label.setFont(ui_font(11, 400))
        self.version_label.setStyleSheet(f"color: {tokens.Win.TEXT_FAINT};")
        # The rail's width is fixed (NAV_W); a version line can run longer
        # than that, and this label has no room to grow into. Wrap rather
        # than let Qt silently clip it to a single line.
        self.version_label.setWordWrap(True)
        column.addWidget(self.version_label)
        self.tour_button = SecondaryButton(tr("Show the tour"))
        self.tour_button.clicked.connect(self.tourRequested)
        self.tour_button.setVisible(can_tour)
        column.addWidget(self.tour_button)
        self.report_button = SecondaryButton(tr("Report a problem…"))
        self.report_button.clicked.connect(self.reportRequested)
        # Hidden with no controller to hand the click to, rather than shown
        # doing nothing.
        self.report_button.setVisible(can_report)
        column.addWidget(self.report_button)
