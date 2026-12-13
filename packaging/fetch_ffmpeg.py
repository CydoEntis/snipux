"""Fetches the ffmpeg the Windows downloads and the AppImage carry.

    python packaging/fetch_ffmpeg.py win64 build/ffmpeg
    python packaging/fetch_ffmpeg.py linux64 build/ffmpeg-linux

Leaves the folder holding the `ffmpeg` (or `ffmpeg.exe`) program, its
licence and a note of where its source is -- exactly what goes, as it is,
into the bundle's `ffmpeg/` folder (`snipux.ffmpeg.BUNDLED_FOLDER`).

An LGPL build, BtbN/FFmpeg-Builds' `lgpl` variant: snipux's downloads stay
LGPL all through, and the one thing it gives up is x264, which is GPL. It
still has OpenH264 for MP4, VP9 and Opus for WebM, the graphics cards'
H.264 encoders, `ddagrab` on Windows and PulseAudio on Linux -- everything
snipux asks ffmpeg for. Pinned to one month-end autobuild, which BtbN keeps
when it prunes the daily ones, and checked against its SHA-256 before
anything in it is used: it is a program that is then run, so it is build
input like appimagetool (packaging/linux/build_appimage.sh). Moving to a new
build means changing `RELEASE`, `VERSION` and both digests together.

Run by packaging/windows/build.ps1 and packaging/linux/build_appimage.sh.
Python's standard library only, so any Python that can run the build can run
this.
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

RELEASE = "autobuild-2026-11-30-12-45"
VERSION = "n9.1-7-gb19b76de55"
# The FFmpeg commit that build is of, on its release/9.1 branch.
COMMIT = "b19b76de55"
_DOWNLOADS = f"https://github.com/BtbN/FFmpeg-Builds/releases/download/{RELEASE}"


@dataclass(frozen=True)
class Build:
    archive: str
    sha256: str
    program: str

    @property
    def url(self) -> str:
        return f"{_DOWNLOADS}/{self.archive}"

    @property
    def folder(self) -> str:
        """The folder everything in the archive sits in."""
        return self.archive.removesuffix(".zip").removesuffix(".tar.xz")


BUILDS = {
    "win64": Build(
        archive=f"ffmpeg-{VERSION}-win64-lgpl-9.1.zip",
        sha256="b6542fbb6d391bab3c52f77210e2403b3804b90241c3099f8497d8f4ca772536",
        program="ffmpeg.exe",
    ),
    "linux64": Build(
        archive=f"ffmpeg-{VERSION}-linux64-lgpl-9.1.tar.xz",
        sha256="bf268ec74d429d326b1aabcce78012d463f383ada0a2d1c438f9343a753cb1d6",
        program="ffmpeg",
    ),
}

SOURCE_NOTE = f"""\
This is FFmpeg {VERSION}, an LGPL build (version 3 or later; LICENSE.txt
beside this file). snipux runs it as a separate program and never links it,
so it can be replaced by any other ffmpeg build of your own: put that one
here under the same name.

Built by BtbN/FFmpeg-Builds, release {RELEASE}:
  {_DOWNLOADS}/

Its source:
  FFmpeg, commit {COMMIT} on the release/9.1 branch
    https://github.com/FFmpeg/FFmpeg/tree/{COMMIT}
    https://ffmpeg.org/download.html
  the scripts it was built with, which name every library in it and the
  exact source of each
    https://github.com/BtbN/FFmpeg-Builds
"""


class FetchError(Exception):
    pass


def fetch(target: str, destination: Path, cache: Path, opener=urllib.request.urlopen) -> Path:
    """`destination`, holding the program, its licence and the source note.
    The archive is kept in `cache` and downloaded only when it is not
    there already with the right digest."""
    build = BUILDS[target]
    archive = cache / build.archive
    if not _matches(archive, build.sha256):
        _download(build, archive, opener)
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    _extract(archive, build, destination)
    (destination / "SOURCE.txt").write_text(SOURCE_NOTE, encoding="utf-8")
    return destination


def _download(build: Build, archive: Path, opener) -> None:
    """Written under .part until it passes, so a broken or altered
    download is never left where the next build would trust it."""
    archive.parent.mkdir(parents=True, exist_ok=True)
    part = archive.with_name(archive.name + ".part")
    print(f"Fetching {build.url}...")
    with opener(build.url) as response, open(part, "wb") as out:
        shutil.copyfileobj(response, out, length=1 << 20)
    if not _matches(part, build.sha256):
        part.unlink()
        raise FetchError(f"{build.archive} does not match its recorded SHA-256")
    part.replace(archive)


def _matches(path: Path, sha256: str) -> bool:
    if not path.is_file():
        return False
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest() == sha256


def _extract(archive: Path, build: Build, destination: Path) -> None:
    wanted = {
        f"{build.folder}/bin/{build.program}": build.program,
        f"{build.folder}/LICENSE.txt": "LICENSE.txt",
    }
    found = _extract_zip if archive.name.endswith(".zip") else _extract_tar
    missing = set(wanted.values()) - found(archive, wanted, destination)
    if missing:
        raise FetchError(f"{build.archive} has no {', '.join(sorted(missing))}")
    (destination / build.program).chmod(0o755)


def _extract_zip(archive: Path, wanted: dict[str, str], destination: Path) -> set[str]:
    written = set()
    with zipfile.ZipFile(archive) as bundle:
        for member, name in wanted.items():
            if member in bundle.namelist():
                with bundle.open(member) as source, open(destination / name, "wb") as out:
                    shutil.copyfileobj(source, out, length=1 << 20)
                written.add(name)
    return written


def _extract_tar(archive: Path, wanted: dict[str, str], destination: Path) -> set[str]:
    written = set()
    with tarfile.open(archive, "r:xz") as bundle:
        for member in bundle:
            name = wanted.get(member.name)
            if name is None or not member.isfile():
                continue
            with bundle.extractfile(member) as source, open(destination / name, "wb") as out:
                shutil.copyfileobj(source, out, length=1 << 20)
            written.add(name)
    return written


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in BUILDS:
        print(f"usage: fetch_ffmpeg.py {{{','.join(BUILDS)}}} DESTINATION", file=sys.stderr)
        return 2
    destination = Path(argv[1]).resolve()
    try:
        fetch(argv[0], destination, cache=destination.parent)
    except (OSError, FetchError) as exc:
        print(f"error: could not fetch ffmpeg: {exc}", file=sys.stderr)
        return 1
    print(f"ffmpeg {VERSION} is in {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
