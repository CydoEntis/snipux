"""Qt's own words in the same language: the standard dialog buttons, the file
chooser, the menu a text field opens on right-click. And Qt's way of listing
things in it.

Qt ships them as `qtbase_<language>.qm` beside its libraries. The bundles
keep only the six snipux needs (packaging/bundle_data.py).
"""

from __future__ import annotations

from pathlib import Path

import PySide6
from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator

from .catalog import language
from .languages import ENGLISH

# A translator Qt is still using must not be collected.
_installed: list[QTranslator] = []


def listed(items: list[str]) -> str:
    """`items` the way a sentence in the language in use lists them: "A, B
    and C", "A, B und C", "A、B、C". snipux's English has no comma before
    "and", which is Britain's way."""
    chosen = language()
    return QLocale("en_GB" if chosen == ENGLISH else chosen).createSeparatedList(items)


def qt_translations_dirs() -> list[Path]:
    """Where Qt's translations may be: where Qt says, then where PySide6
    keeps them on Linux and on Windows -- which is also where the bundles
    put them, should Qt not know it is in one."""
    pyside = Path(PySide6.__file__).resolve().parent
    return [
        Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)),
        pyside / "Qt" / "translations",
        pyside / "translations",
    ]


def install_qt_translator(folders: list[Path] | None = None) -> bool:
    """Load Qt's translation for the language in use into the running
    application. False when there is none to load: English, or a Qt
    without the file -- Qt's words then stay in English, which is all
    that costs."""
    chosen = language()
    if chosen == ENGLISH:
        return False
    translator = QTranslator()
    for folder in folders or qt_translations_dirs():
        if translator.load(f"qtbase_{chosen}", str(folder)):
            QCoreApplication.installTranslator(translator)
            _installed.append(translator)
            return True
    return False
