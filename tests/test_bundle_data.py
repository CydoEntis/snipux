"""What the PyInstaller bundles carry of translations: snipux's catalogs, and of
Qt's own only its common words in the languages snipux speaks."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from snipux import i18n

ROOT = Path(__file__).resolve().parent.parent


def _bundle_data():
    spec = importlib.util.spec_from_file_location(
        "bundle_data", ROOT / "packaging" / "bundle_data.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_bundles_know_the_languages_snipux_speaks():
    assert sorted(_bundle_data().QT_LANGUAGES) == sorted(i18n.TRANSLATED)


def test_only_qts_common_words_in_those_languages_are_kept():
    folder = "PySide6/Qt/translations/"
    names = ["qtbase_de.qm", "qtbase_pt_BR.qm", "qtbase_it.qm", "qt_de.qm",
             "qtmultimedia_ja.qm", "qtbase_zh_CN.qm", "qtbase_zh_TW.qm"]
    entries = [(folder + name, "/src/" + name, "DATA") for name in names]
    entries.append(("snipux/design/icons/copy.svg", "/src/copy.svg", "DATA"))

    kept = [dest for dest, _src, _kind in _bundle_data().without_qt_translations(entries, folder)]

    assert kept == [
        folder + "qtbase_de.qm", folder + "qtbase_pt_BR.qm", folder + "qtbase_zh_CN.qm",
        "snipux/design/icons/copy.svg",
    ]


def test_a_windows_path_is_matched_too():
    folder = "PySide6/translations/"
    entries = [("PySide6\\translations\\qtbase_fr.qm", "x", "DATA"),
               ("PySide6\\translations\\qtbase_ko.qm", "x", "DATA")]

    kept = _bundle_data().without_qt_translations(entries, folder)

    assert [dest for dest, _src, _kind in kept] == ["PySide6\\translations\\qtbase_fr.qm"]


def test_what_is_new_is_bundled():
    assert (str(ROOT / "CHANGELOG.md"), "snipux") in _bundle_data().bundle_datas(ROOT)


def test_the_catalogs_are_bundled():
    datas = _bundle_data().bundle_datas(ROOT)

    assert (str(ROOT / "snipux" / "i18n" / "catalogs"), "snipux/i18n/catalogs") in datas


def test_the_interface_and_what_draws_it_are_bundled():
    folder = "PySide6/Qt/translations/"
    pak = (folder + "qtwebengine_locales/en-US.pak", "x", "DATA")
    other = (folder + "qtwebengine_locales/de.pak", "x", "DATA")

    datas = _bundle_data().bundle_datas(ROOT)

    assert (str(ROOT / "snipux" / "webui" / "page"), "snipux/webui/page") in datas
    assert _bundle_data().without_qt_translations([pak, other], folder) == [pak]
