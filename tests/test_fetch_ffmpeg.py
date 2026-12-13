"""packaging/fetch_ffmpeg.py: the pinned LGPL ffmpeg the downloads carry,
fetched and checked against its digest -- from archives made here, never
the network."""

from __future__ import annotations

import calendar
import hashlib
import importlib.util
import io
import re
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _module():
    spec = importlib.util.spec_from_file_location(
        "fetch_ffmpeg", ROOT / "packaging" / "fetch_ffmpeg.py"
    )
    module = importlib.util.module_from_spec(spec)
    # Before running it: on Python 3.12 a dataclass looks its own module up
    # in sys.modules, and one loaded from a path is not there otherwise.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


fetch_ffmpeg = _module()
FOLDER = "ffmpeg-test-win64-lgpl"


def _zip(members: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return out.getvalue()


def _tar_xz(members: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:xz") as archive:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return out.getvalue()


WHOLE = {f"{FOLDER}/bin/ffmpeg.exe": b"MZ program", f"{FOLDER}/LICENSE.txt": b"LGPL v3",
         f"{FOLDER}/bin/ffplay.exe": b"not wanted"}


def _pinned(monkeypatch, payload: bytes, archive=f"{FOLDER}.zip", program="ffmpeg.exe"):
    """`test` pinned to `payload`, and an opener that serves it, counting."""
    build = fetch_ffmpeg.Build(archive, hashlib.sha256(payload).hexdigest(), program)
    monkeypatch.setitem(fetch_ffmpeg.BUILDS, "test", build)
    served = []

    def opener(url):
        served.append(url)
        return io.BytesIO(payload)

    return opener, served


class TestThePins:
    def test_windows_and_linux_are_pinned(self):
        assert set(fetch_ffmpeg.BUILDS) == {"win64", "linux64"}

    @pytest.mark.parametrize("target", ["win64", "linux64"])
    def test_each_is_an_lgpl_build_of_one_release_with_a_digest(self, target):
        build = fetch_ffmpeg.BUILDS[target]

        assert "-lgpl" in build.archive and "gpl-shared" not in build.archive
        assert build.url.startswith(
            f"https://github.com/BtbN/FFmpeg-Builds/releases/download/{fetch_ffmpeg.RELEASE}/"
        )
        assert fetch_ffmpeg.VERSION in build.archive
        assert re.fullmatch(r"[0-9a-f]{64}", build.sha256)

    def test_it_is_a_month_end_build_which_btbn_keeps(self):
        # The daily ones are pruned after a couple of weeks; a pin to one
        # would break every build once it went.
        dated = re.fullmatch(r"autobuild-(\d{4})-(\d{2})-(\d{2})-\d{2}-\d{2}", fetch_ffmpeg.RELEASE)
        year, month, day = map(int, dated.groups())
        assert day == calendar.monthrange(year, month)[1]

    def test_the_source_note_names_the_commit_and_the_build_scripts(self):
        assert fetch_ffmpeg.COMMIT in fetch_ffmpeg.SOURCE_NOTE
        assert "https://github.com/BtbN/FFmpeg-Builds" in fetch_ffmpeg.SOURCE_NOTE
        assert "LGPL" in fetch_ffmpeg.SOURCE_NOTE


class TestFetching:
    def test_the_program_its_licence_and_the_source_note_are_left(self, monkeypatch, tmp_path):
        opener, _served = _pinned(monkeypatch, _zip(WHOLE))

        out = fetch_ffmpeg.fetch("test", tmp_path / "ffmpeg", tmp_path, opener)

        assert sorted(p.name for p in out.iterdir()) == ["LICENSE.txt", "SOURCE.txt", "ffmpeg.exe"]
        assert (out / "ffmpeg.exe").read_bytes() == b"MZ program"

    def test_a_tar_xz_is_read_the_same_way(self, monkeypatch, tmp_path):
        members = {f"{FOLDER}/bin/ffmpeg": b"ELF program", f"{FOLDER}/LICENSE.txt": b"LGPL v3"}
        opener, _served = _pinned(monkeypatch, _tar_xz(members), f"{FOLDER}.tar.xz", "ffmpeg")

        out = fetch_ffmpeg.fetch("test", tmp_path / "ffmpeg", tmp_path, opener)

        assert (out / "ffmpeg").read_bytes() == b"ELF program"
        if sys.platform != "win32":
            assert (out / "ffmpeg").stat().st_mode & 0o111

    def test_a_download_that_does_not_match_its_digest_is_refused_and_removed(
        self, monkeypatch, tmp_path
    ):
        _opener, _served = _pinned(monkeypatch, _zip(WHOLE))

        def altered(url):
            return io.BytesIO(_zip({**WHOLE, f"{FOLDER}/bin/ffmpeg.exe": b"something else"}))

        with pytest.raises(fetch_ffmpeg.FetchError, match="SHA-256"):
            fetch_ffmpeg.fetch("test", tmp_path / "ffmpeg", tmp_path, altered)
        assert list(tmp_path.iterdir()) == []

    def test_an_archive_already_here_is_not_downloaded_again(self, monkeypatch, tmp_path):
        payload = _zip(WHOLE)
        opener, served = _pinned(monkeypatch, payload)
        (tmp_path / f"{FOLDER}.zip").write_bytes(payload)

        fetch_ffmpeg.fetch("test", tmp_path / "ffmpeg", tmp_path, opener)

        assert served == []

    def test_one_here_that_has_changed_is(self, monkeypatch, tmp_path):
        opener, served = _pinned(monkeypatch, _zip(WHOLE))
        (tmp_path / f"{FOLDER}.zip").write_bytes(b"truncated")

        fetch_ffmpeg.fetch("test", tmp_path / "ffmpeg", tmp_path, opener)

        assert len(served) == 1

    def test_an_archive_without_the_program_is_an_error(self, monkeypatch, tmp_path):
        opener, _served = _pinned(monkeypatch, _zip({f"{FOLDER}/LICENSE.txt": b"LGPL v3"}))

        with pytest.raises(fetch_ffmpeg.FetchError, match="ffmpeg.exe"):
            fetch_ffmpeg.fetch("test", tmp_path / "ffmpeg", tmp_path, opener)

    def test_what_a_previous_fetch_left_is_replaced(self, monkeypatch, tmp_path):
        opener, _served = _pinned(monkeypatch, _zip(WHOLE))
        (tmp_path / "ffmpeg").mkdir()
        (tmp_path / "ffmpeg" / "stale.dll").write_bytes(b"old")

        out = fetch_ffmpeg.fetch("test", tmp_path / "ffmpeg", tmp_path, opener)

        assert not (out / "stale.dll").exists()

    def test_an_unknown_target_is_a_usage_error(self, capsys):
        assert fetch_ffmpeg.main(["mac", "out"]) == 2
        assert "usage" in capsys.readouterr().err
