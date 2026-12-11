"""The title bar: the mark, the title, and the three buttons."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QGuiApplication, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from .. import design
from ..design import tokens
from ..i18n import tr
from .fonts import mono_font, ui_font

# Every icon size is the same mark drawn at its own resolution -- see
# design/logo/generate_icons.py. The title bar mark keeps to the three small
# ones because of the size it is shown at; a bigger mark may use the rest.
_LOGO_DIR = design.PACKAGE_DIR / "design" / "logo"
_SMALL_MARK_SIZES = (16, 24, 32)
_LARGE_MARK_SIZES = (48, 64, 128, 256)
_TITLEBAR_MARK_SIZE = 16  # logical px


def title_bar_mark_pixmap(logical_size: int = _TITLEBAR_MARK_SIZE) -> QPixmap:
    """The snipux mark, `logical_size` across, from the artwork size closest
    to the screen's actual pixel density.

    Returns a null QPixmap if the artwork cannot be loaded -- a missing or
    unreadable `design/logo/` must not stop the window from opening, the
    same "a failure must not stop the rest" rule `app`'s
    `load_app_icon()` follows for the tray icon (SNX-81); the caller falls
    back to the plain accent square this used to always be.
    """
    screen = QGuiApplication.primaryScreen()
    dpr = screen.devicePixelRatio() if screen is not None else 1.0
    physical = round(logical_size * dpr)

    sizes = _SMALL_MARK_SIZES
    if logical_size > _TITLEBAR_MARK_SIZE:
        sizes += _LARGE_MARK_SIZES
    size = next((s for s in sizes if s >= physical), sizes[-1])
    pixmap = QPixmap(str(_LOGO_DIR / f"snipux-{size}.png"))
    if pixmap.isNull():
        return pixmap

    if pixmap.width() != physical:
        pixmap = pixmap.scaled(
            physical,
            physical,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


class TitleBarButton(QPushButton):
    """Minimise / maximise / close. Close alone gets a red hover, the way
    every GNOME title bar behaves.
    """

    # What a screen reader says: a glyph has no words of its own.
    _NAMES = {
        "minimize": tr("Minimize"),
        "maximize": tr("Maximize"),
        "restore": tr("Restore"),
        "close": tr("Close"),
        "panel": tr("File list"),
    }

    def __init__(self, icon_name: str, danger: bool = False, parent=None):
        super().__init__(parent)
        metric = tokens.WinMetric
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(metric.TITLEBAR_BTN, metric.TITLEBAR_BTN)
        self.set_glyph(icon_name)
        self.setIconSize(QSize(metric.TITLEBAR_ICON, metric.TITLEBAR_ICON))
        hover = tokens.Win.CLOSE_HOVER if danger else tokens.Win.ROW_HOVER
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none;"
            f" border-radius: {metric.TITLEBAR_BTN_R}px; }}"
            f"QPushButton:hover {{ background: {hover}; }}"
            f"QPushButton:focus {{ border: 1px solid {tokens.Win.ICON_IDLE}; }}"
        )

    def set_glyph(self, icon_name: str) -> None:
        self.glyph = icon_name
        self.setAccessibleName(self._NAMES.get(icon_name, icon_name))
        self.setIcon(design.icon(icon_name, tokens.Win.TITLEBAR_ICON))


class TitleBar(QWidget):
    """Views only: the window it heads decides what the buttons do."""

    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(tokens.WinMetric.TITLEBAR_H)
        self.setStyleSheet("background: transparent;")
        self.mark = _mark_label()
        self.label = _text_label(ui_font(12.5, 500), tokens.Win.TEXT_TITLE)
        self.label.setText(title)
        self.detail = _text_label(mono_font(11), tokens.Win.TEXT_FAINT)
        self.minimise_button = TitleBarButton("minimize")
        self.maximise_button = TitleBarButton("maximize")
        self.maximise_button.setToolTip(tr("Maximize"))
        self.close_button = TitleBarButton("close", danger=True)

        row = QHBoxLayout(self)
        row.setContentsMargins(13, 0, 8, 0)
        row.setSpacing(9)
        for widget in (self.mark, self.label, self.detail):
            row.addWidget(widget)
        row.addStretch()
        for button in (self.minimise_button, self.maximise_button, self.close_button):
            row.addWidget(button)

    def show_maximised(self, maximised: bool) -> None:
        self.maximise_button.set_glyph("restore" if maximised else "maximize")
        self.maximise_button.setToolTip(tr("Restore") if maximised else tr("Maximize"))


def _mark_label() -> QLabel:
    # The app mark, drawn from SNX-102's small-size artwork rather than
    # the plain accent square this used to be (SNX-106) -- see
    # title_bar_mark_pixmap(). A null pixmap (artwork missing/broken)
    # falls back to that square rather than leaving the label blank.
    mark = QLabel()
    mark.setFixedSize(_TITLEBAR_MARK_SIZE, _TITLEBAR_MARK_SIZE)
    pixmap = title_bar_mark_pixmap()
    if pixmap.isNull():
        mark.setFixedSize(10, 10)
        mark.setStyleSheet(f"background: {tokens.Color.ACCENT}; border-radius: 3px;")
    else:
        mark.setPixmap(pixmap)
    return mark


def _text_label(font: QFont, colour: str) -> QLabel:
    label = QLabel()
    label.setFont(font)
    label.setStyleSheet(f"color: {colour};")
    return label
