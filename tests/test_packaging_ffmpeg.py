"""Where the packaging puts the ffmpeg the downloads carry, and that it is
where `snipux.ffmpeg.bundled_binary()` looks: the Windows exes and the
AppImage carry it, the .deb only recommends one. Read off the scripts, as
nothing here can run a build."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from snipux import ffmpeg

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / "packaging"


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _bundle_data():
    spec = importlib.util.spec_from_file_location("bundle_data", PACKAGING / "bundle_data.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_specs_folder_is_the_one_snipux_looks_in():
    assert _bundle_data().FFMPEG_FOLDER == ffmpeg.BUNDLED_FOLDER


def test_a_build_that_fetched_none_carries_none(tmp_path):
    assert _bundle_data().ffmpeg_datas(tmp_path) == []


def test_a_fetched_one_is_carried_with_its_licence_as_one_folder(tmp_path):
    (tmp_path / "ffmpeg.exe").write_bytes(b"MZ")

    assert _bundle_data().ffmpeg_datas(tmp_path) == [(str(tmp_path), ffmpeg.BUNDLED_FOLDER)]


def test_windows_fetches_it_where_its_spec_reads_it():
    build = _read("packaging/windows/build.ps1")
    spec = _read("packaging/windows/snipux.spec")

    assert "packaging/fetch_ffmpeg.py win64 build/ffmpeg" in build
    assert build.index("fetch_ffmpeg.py") < build.index("PyInstaller packaging/windows/snipux.spec")
    assert '_REPO_ROOT / "build" / "ffmpeg"' in spec
    assert "ffmpeg_datas(_ffmpeg_dir)" in spec


def test_only_the_windows_spec_carries_it():
    assert "ffmpeg_datas" not in _read("packaging/linux/snipux.spec")


def test_the_appimage_puts_it_among_the_bundles_libraries():
    script = _read("packaging/linux/build_appimage.sh")

    assert 'FFMPEG_TARGET="linux64"' in script
    assert 'fetch_ffmpeg.py" "$FFMPEG_TARGET"' in script
    assert f'"$APPDIR/usr/bin/_internal/{ffmpeg.BUNDLED_FOLDER}/"' in script


def test_the_deb_recommends_it_and_carries_none():
    script = _read("packaging/linux/build_deb.sh")

    assert "fetch_ffmpeg" not in script
    recommends = next(line for line in script.splitlines() if line.startswith("Recommends:"))
    assert "ffmpeg" in [name.strip(",") for name in recommends.split()[1:]]
    assert not any(line.startswith("Depends:") and "ffmpeg" in line for line in script.splitlines())


def test_the_workflow_checks_each_download_carries_it():
    workflow = _read(".github/workflows/packages.yml")

    assert "name: Check only the AppImage carries ffmpeg" in workflow
    assert "build/AppDir/usr/bin/_internal/ffmpeg" in workflow
    assert "name: Check the exes carry ffmpeg" in workflow
    assert '"dist/snipux/_internal/ffmpeg", "$env:LOCALAPPDATA/snipux/_internal/ffmpeg"' in workflow


def test_the_notices_name_the_program_and_where_its_source_is():
    notices = _read("THIRD-PARTY-NOTICES.md")

    assert "_internal/ffmpeg/" in notices
    assert "SOURCE.txt" in notices
