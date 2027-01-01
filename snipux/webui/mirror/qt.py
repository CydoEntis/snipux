"""Qt's own widgets."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QFontInfo
from PySide6.QtGui import Qt as GuiQt
from PySide6.QtWidgets import (
    QAbstractButton, QCheckBox, QComboBox, QLabel, QLineEdit, QMenu, QPlainTextEdit, QProgressBar,
    QScrollArea, QSlider, QStackedWidget,
)

from ...design import icon_name
from .drawing import answers, draws

_WIDGETS = "PySide6.QtWidgets"


@draws(f"{_WIDGETS}.QLabel")
def label(widget: QLabel, mirror) -> dict:
    if not widget.pixmap().isNull():
        ratio = widget.pixmap().devicePixelRatio()
        size = [round(widget.pixmap().width() / ratio), round(widget.pixmap().height() / ratio)]
        return {"kind": "picture", "picture": mirror.pictures.add(widget.pixmap()), "size": size}
    return {"kind": "text", **words(widget)}


def words(widget: QLabel) -> dict:
    font = widget.font()
    found = {
        "text": widget.text(),
        "role": widget.property("kit") or "",
        "px": font.pixelSize() if font.pixelSize() > 0 else round(QFontInfo(font).pixelSize()),
        "weight": font.weight(),
    }
    if found["role"] == "section":
        # Written in capitals for Qt; the page has a quieter way to say it.
        found["text"] = found["text"].capitalize()
    if is_rich(widget):
        found["rich"] = True
    if QFontInfo(font).fixedPitch():
        found["mono"] = True
    if widget.wordWrap():
        found["wraps"] = True
    return found


def is_rich(widget: QLabel) -> bool:
    if widget.textFormat() == Qt.TextFormat.AutoText:
        return GuiQt.mightBeRichText(widget.text())
    return widget.textFormat() == Qt.TextFormat.RichText


@answers("link", f"{_WIDGETS}.QLabel")
def follow(widget: QLabel, address: str) -> None:
    widget.linkActivated.emit(address)


@draws(f"{_WIDGETS}.QAbstractButton")
def button(widget: QAbstractButton, mirror) -> dict:
    found = {"kind": "button", "text": plain(widget.text()), "role": widget.property("kit") or ""}
    if not widget.icon().isNull():
        found["icon"] = icon_name(widget.icon())
    if widget.isCheckable():
        found["on"] = widget.isChecked()
    if widget.property("busy"):
        found["busy"] = True
    return found


@draws(f"{_WIDGETS}.QCheckBox")
def tick(widget: QCheckBox, mirror) -> dict:
    return {"kind": "tick", "on": widget.isChecked(), "text": plain(widget.text())}


def plain(text: str) -> str:
    """Without Qt's mnemonic marks."""
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&")


@answers("press", f"{_WIDGETS}.QAbstractButton")
def press(widget: QAbstractButton, _value) -> None:
    widget.click()


@draws(f"{_WIDGETS}.QLineEdit")
def field(widget: QLineEdit, mirror) -> dict:
    return {
        "kind": "field",
        "value": widget.text(),
        "placeholder": widget.placeholderText(),
        "mono": QFontInfo(widget.font()).fixedPitch(),
        "secret": widget.echoMode() != QLineEdit.EchoMode.Normal,
        "fixed": widget.isReadOnly(),
    }


@answers("type", f"{_WIDGETS}.QLineEdit")
def type_into(widget: QLineEdit, text: str) -> None:
    widget.setText(text)
    widget.textEdited.emit(text)


@answers("enter", f"{_WIDGETS}.QLineEdit")
def enter(widget: QLineEdit, _value) -> None:
    widget.returnPressed.emit()


@answers("left", f"{_WIDGETS}.QLineEdit")
def leave(widget: QLineEdit, _value) -> None:
    widget.editingFinished.emit()


@draws(f"{_WIDGETS}.QPlainTextEdit")
def writing(widget: QPlainTextEdit, mirror) -> dict:
    return {
        "kind": "writing",
        "value": widget.toPlainText(),
        "placeholder": widget.placeholderText(),
        "fixed": widget.isReadOnly(),
    }


@answers("type", f"{_WIDGETS}.QPlainTextEdit")
def write(widget: QPlainTextEdit, text: str) -> None:
    widget.setPlainText(text)


@draws(f"{_WIDGETS}.QComboBox")
def choice(widget: QComboBox, mirror) -> dict:
    return {
        "kind": "choice",
        "value": widget.currentIndex(),
        "options": [widget.itemText(index) for index in range(widget.count())],
    }


@answers("pick", f"{_WIDGETS}.QComboBox")
def pick(widget: QComboBox, index: int) -> None:
    widget.setCurrentIndex(index)
    widget.activated.emit(index)


@draws(f"{_WIDGETS}.QSlider")
def slider(widget: QSlider, mirror) -> dict:
    return {
        "kind": "slider", "value": widget.value(),
        "from": widget.minimum(), "to": widget.maximum(),
    }


@answers("slide", f"{_WIDGETS}.QSlider")
def slide(widget: QSlider, value: int) -> None:
    widget.setValue(value)


@draws(f"{_WIDGETS}.QProgressBar")
def progress(widget: QProgressBar, mirror) -> dict:
    return {
        "kind": "progress", "value": widget.value(),
        "from": widget.minimum(), "to": widget.maximum(),
    }


@draws(f"{_WIDGETS}.QScrollArea")
def scroll(widget: QScrollArea, mirror) -> dict:
    return {"kind": "scroll", "children": mirror.nodes([widget.widget()])}


@draws(f"{_WIDGETS}.QStackedWidget")
def stack(widget: QStackedWidget, mirror) -> dict:
    return {"kind": "stack", "children": mirror.nodes([widget.currentWidget()])}


def menu_items(menu: QMenu, mirror) -> list[dict]:
    """What `menu` offers. The page has a menu of its own to show it in."""
    return [
        {
            "id": mirror.known(action), "label": plain(action.text()),
            "keys": action.shortcut().toString(), "disabled": not action.isEnabled(),
            "on": action.isChecked() if action.isCheckable() else None,
        }
        for action in menu.actions() if not action.isSeparator() and action.isVisible()
    ]


@answers("press", "PySide6.QtGui.QAction")
def choose(action: QAction, _value) -> None:
    action.trigger()
