"""The translation layer: choosing a language, looking text up, counting, and
Qt's own words."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6 import QtCore
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from snipux import i18n, setup_desktop
from snipux.i18n import choice, languages, qt
from snipux.i18n.catalog import read_catalog

# Just the header Qt looks for: enough for QTranslator.load to take it.
EMPTY_QM = bytes.fromhex("3CB86418CAEF9C95CD211CBF60A1BDDD")


@pytest.fixture
def speak(tmp_path):
    """Use a language whose catalog is `entries`, and English again after."""

    def use(language: str, entries: dict) -> None:
        (tmp_path / f"{language}.json").write_text(json.dumps(entries), encoding="utf-8")
        i18n.set_language(language, tmp_path)

    yield use
    i18n.set_language(i18n.ENGLISH)


class TestLookingTextUp:
    def test_english_is_the_text_itself(self):
        assert i18n.tr("Copy") == "Copy"

    def test_a_translated_entry(self, speak):
        speak("de", {"Copy": "Kopieren"})

        assert i18n.tr("Copy") == "Kopieren"

    def test_placeholders_are_filled_after_translating(self, speak):
        speak("de", {"Saved to {folder}": "In {folder} gespeichert"})

        assert i18n.tr("Saved to {folder}", folder="Bilder") == "In Bilder gespeichert"

    def test_a_missing_entry_is_the_english(self, speak):
        speak("fr", {})

        assert i18n.tr("Saved to {folder}", folder="x") == "Saved to x"

    @pytest.mark.parametrize("entry", [None, 3, ["a"], {"a": 1}])
    def test_an_entry_of_the_wrong_kind_is_the_english(self, speak, entry):
        speak("es", {"Copy": entry})

        assert i18n.tr("Copy") == "Copy"

    def test_a_translation_with_a_wrong_placeholder_is_the_english(self, speak):
        speak("es", {"Saved to {folder}": "Guardado en {carpeta}"})

        assert i18n.tr("Saved to {folder}", folder="x") == "Saved to x"

    def test_a_placeholder_may_have_any_name(self):
        assert i18n.tr("Copied: {text}", text="hi") == "Copied: hi"
        assert i18n.ntr("{n} {count}", "{n} {count}s", 2, count="x") == "2 xs"

    def test_braces_are_left_alone_when_nothing_is_filled_in(self):
        assert i18n.tr("Use {date} in the name") == "Use {date} in the name"

    def test_an_unreadable_catalog_is_english(self, tmp_path):
        (tmp_path / "ja.json").write_text("{not json", encoding="utf-8")

        assert read_catalog("ja", tmp_path) == {}

    def test_a_language_snipux_does_not_speak_is_english(self):
        i18n.set_language("tlh")

        assert i18n.language() == i18n.ENGLISH


class TestCounting:
    FORMS = ["{n} Änderung", "{n} Änderungen"]

    def test_english_has_one_and_many(self):
        assert i18n.ntr("{n} change", "{n} changes", 1) == "1 change"
        assert i18n.ntr("{n} change", "{n} changes", 0) == "0 changes"
        assert i18n.ntr("{n} change", "{n} changes", 3) == "3 changes"

    def test_german_has_one_and_many(self, speak):
        speak("de", {"{n} change": self.FORMS})

        assert i18n.ntr("{n} change", "{n} changes", 1) == "1 Änderung"
        assert i18n.ntr("{n} change", "{n} changes", 0) == "0 Änderungen"

    @pytest.mark.parametrize("language", ["fr", "pt_BR"])
    def test_zero_is_singular_in_french_and_portuguese(self, speak, language):
        speak(language, {"{n} change": ["{n} un", "{n} plus"]})

        assert i18n.ntr("{n} change", "{n} changes", 0) == "0 un"
        assert i18n.ntr("{n} change", "{n} changes", 1) == "1 un"
        assert i18n.ntr("{n} change", "{n} changes", 2) == "2 plus"

    @pytest.mark.parametrize("language", ["ja", "zh_CN"])
    def test_japanese_and_chinese_have_one_form(self, speak, language):
        speak(language, {"{n} change": ["{n} 件"]})

        assert i18n.ntr("{n} change", "{n} changes", 1) == "1 件"
        assert i18n.ntr("{n} change", "{n} changes", 7) == "7 件"

    def test_the_wrong_number_of_forms_is_the_english(self, speak):
        speak("ja", {"{n} change": self.FORMS})

        assert i18n.ntr("{n} change", "{n} changes", 2) == "2 changes"

    def test_other_values_are_filled_too(self, speak):
        speak("de", {"{n} file in {folder}": ["{n} Datei in {folder}", "{n} Dateien in {folder}"]})

        assert i18n.ntr("{n} file in {folder}", "{n} files in {folder}", 2, folder="A") == (
            "2 Dateien in A"
        )


class TestListing:
    def test_english_lists_with_no_comma_before_and(self):
        assert qt.listed(["A", "B", "C"]) == "A, B and C"
        assert qt.listed(["A"]) == "A"

    def test_another_language_lists_its_own_way(self, speak):
        speak("de", {})

        assert qt.listed(["A", "B", "C"]) == "A, B und C"


class TestChoosingTheLanguage:
    def test_the_system_is_followed_until_one_is_chosen(self, tmp_path):
        assert setup_desktop.load_language(tmp_path) == i18n.SYSTEM

    def test_a_chosen_language_is_kept(self, tmp_path):
        assert setup_desktop.save_language("ja", tmp_path)

        assert setup_desktop.load_language(tmp_path) == "ja"
        assert choice.chosen_language(tmp_path) == "ja"

    @pytest.mark.parametrize("stored", ['"xx"', "3", "null", '["de"]'])
    def test_anything_else_stored_follows_the_system(self, tmp_path, stored):
        (tmp_path / "config.json").write_text(f'{{"language": {stored}}}')

        assert setup_desktop.load_language(tmp_path) == i18n.SYSTEM

    def test_following_the_system_reads_its_locale(self, tmp_path, monkeypatch):
        real = QtCore.QLocale

        class GermanSystem:
            @staticmethod
            def system():
                return real("de_AT")

        monkeypatch.setattr(QtCore, "QLocale", GermanSystem)

        assert choice.chosen_language(tmp_path) == "de"

    @pytest.mark.parametrize(
        "locale, language",
        [
            ("de_DE", "de"), ("es_MX", "es"), ("fr_CA", "fr"), ("ja_JP", "ja"),
            ("pt_BR", "pt_BR"), ("pt_PT", "pt_BR"), ("zh_CN", "zh_CN"),
            ("zh_SG", "zh_CN"), ("zh_TW", "en"), ("nl_NL", "en"), ("en_GB", "en"),
            ("C", "en"), ("", "en"),
        ],
    )
    def test_a_system_language_snipux_does_not_speak_is_english(self, locale, language):
        assert languages.language_for_locale(locale) == language

    def test_deciding_keeps_a_language_already_chosen(self):
        assert choice.decide_language() == i18n.ENGLISH


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class TestQtsOwnWords:
    @pytest.fixture(autouse=True)
    def _remove_translators(self, qapp):
        yield
        for translator in qt._installed:
            QCoreApplication.removeTranslator(translator)
        qt._installed.clear()
        i18n.set_language(i18n.ENGLISH)

    def test_english_loads_nothing(self, tmp_path):
        (tmp_path / "qtbase_en.qm").write_bytes(EMPTY_QM)

        assert not qt.install_qt_translator([tmp_path])

    def test_the_chosen_language_is_loaded(self, tmp_path):
        (tmp_path / "qtbase_pt_BR.qm").write_bytes(EMPTY_QM)
        i18n.set_language("pt_BR", tmp_path)

        assert qt.install_qt_translator([tmp_path / "missing", tmp_path])
        assert len(qt._installed) == 1

    def test_no_file_is_no_translator(self, tmp_path):
        i18n.set_language("ja", tmp_path)

        assert not qt.install_qt_translator([tmp_path])
        assert qt._installed == []

    def test_qt_is_asked_where_its_translations_are(self):
        assert qt.qt_translations_dirs()[0] == Path(
            QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.TranslationsPath)
        )


class TestDecidingAtStart:
    """In a process of its own, as the app starts: nothing has chosen yet."""

    @staticmethod
    def _language_after(importing: str, tmp_path) -> str:
        (tmp_path / "snipux").mkdir()
        (tmp_path / "snipux" / "config.json").write_text('{"language": "ja"}')
        code = f"import {importing}; from snipux import i18n; print(i18n.language())"
        environment = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path), "LANG": "C", "LC_ALL": "C"}
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=Path(__file__).resolve().parent.parent,
            capture_output=True, text=True, timeout=60, env=environment,
        )
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    def test_the_app_speaks_the_chosen_language(self, tmp_path):
        assert self._language_after("snipux.app", tmp_path) == "ja"

    def test_text_translated_before_the_setting_can_be_read_follows_the_system(self, tmp_path):
        """Not the app: a script that loads the design values first. It must
        not fail to import; the system's language is what it gets."""
        assert self._language_after("snipux.design.tokens", tmp_path) == "en"
