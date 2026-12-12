"""packaging/stamp_version.py: how a nightly build gets its number."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import pytest

from snipux.updates import versions

ROOT = Path(__file__).resolve().parent.parent


def _stamper():
    spec = importlib.util.spec_from_file_location(
        "stamp_version", ROOT / "packaging" / "stamp_version.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def checkout(tmp_path):
    (tmp_path / "snipux").mkdir()
    shutil.copy(ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    shutil.copy(ROOT / "snipux" / "__init__.py", tmp_path / "snipux" / "__init__.py")
    return tmp_path


def _read(checkout: Path, name: str) -> str:
    return (checkout / name).read_text(encoding="utf-8")


def test_both_files_get_the_nightly_number(checkout):
    _stamper().stamp("1.17.0.dev20261213", checkout)

    assert 'version = "1.17.0.dev20261213"' in _read(checkout, "pyproject.toml")
    assert '__version__ = "1.17.0.dev20261213"' in _read(checkout, "snipux/__init__.py")


def test_the_number_is_one_the_app_reads_as_a_nightly(checkout):
    _stamper().stamp("1.17.0.dev20261213", checkout)

    assert versions.shown("1.17.0.dev20261213") == "1.17.0-nightly.20261213"


def test_nothing_else_changes(checkout):
    before = _read(checkout, "pyproject.toml")

    _stamper().stamp("1.17.0.dev20261213", checkout)

    changed = [
        (old, new) for old, new in zip(before.splitlines(), _read(checkout, "pyproject.toml").splitlines())
        if old != new
    ]
    assert len(changed) == 1


@pytest.mark.parametrize("version", ["1.17.0-nightly.20261213", "v1.17.0", "1.17", ""])
def test_a_number_in_another_form_is_refused(checkout, version):
    with pytest.raises(SystemExit):
        _stamper().stamp(version, checkout)
