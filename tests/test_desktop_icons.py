"""The app icon in the hicolor theme, and as a Windows `.ico`."""

from pathlib import Path

import pytest

from snipux import setup_desktop
from snipux.setup_desktop import icons

pytestmark = pytest.mark.usefixtures("never_touch_the_real_desktop")


class TestInstallIcons:
    """SNX-81: `install_icons()` is what places the vendored
    `design/logo/snipux-<size>.png` files into the layout GNOME's app list
    and window switcher actually search -- `hicolor_dir/<size>x<size>/
    apps/snipux.png` -- rather than `Icon=snipux` in the desktop entry
    resolving to nothing.
    """

    def test_copies_every_vendored_size_into_its_own_hicolor_directory(self, tmp_path):
        hicolor_dir = tmp_path / "hicolor"

        result = setup_desktop.install_icons(hicolor_dir)

        assert result is True
        for path in icons.LOGO_DIR.glob("snipux-*.png"):
            size = path.stem.split("-", 1)[1]
            installed = hicolor_dir / f"{size}x{size}" / "apps" / "snipux.png"
            assert installed.read_bytes() == path.read_bytes()

    def test_running_twice_leaves_the_same_single_file_per_size(self, tmp_path):
        hicolor_dir = tmp_path / "hicolor"

        setup_desktop.install_icons(hicolor_dir)
        setup_desktop.install_icons(hicolor_dir)

        for size_dir in hicolor_dir.iterdir():
            assert [p.name for p in (size_dir / "apps").iterdir()] == ["snipux.png"]

    def test_one_size_failing_to_write_does_not_stop_the_others(
        self, tmp_path, monkeypatch, capsys
    ):
        hicolor_dir = tmp_path / "hicolor"
        failing_size_dir = hicolor_dir / "16x16"

        real_mkdir = Path.mkdir

        def failing_mkdir(self, *args, **kwargs):
            if self == failing_size_dir / "apps":
                raise PermissionError("no")
            return real_mkdir(self, *args, **kwargs)

        monkeypatch.setattr(Path, "mkdir", failing_mkdir)

        result = setup_desktop.install_icons(hicolor_dir)

        assert result is True  # at least one other size still made it
        assert not (failing_size_dir / "apps" / "snipux.png").exists()
        assert (hicolor_dir / "32x32" / "apps" / "snipux.png").exists()
        out = capsys.readouterr().out
        assert "Note: could not install the 16x16 icon" in out

    def test_reports_and_returns_false_when_nothing_could_be_installed(
        self, tmp_path, monkeypatch, capsys
    ):
        monkeypatch.setattr(icons, "LOGO_DIR", tmp_path / "no-such-logo-dir")

        result = setup_desktop.install_icons(tmp_path / "hicolor")

        assert result is False
        out = capsys.readouterr().out
        assert "no icon theme entries were written" in out


class TestRenderIco:
    """SNX-92: `render_ico()` is `install_icons()`'s Windows counterpart --
    the same vendored `design/logo/snipux-<size>.png` files, packed into
    one `.ico` instead of copied one by one into a hicolor theme.
    """

    HEADER = "<HHH"
    ENTRY = "<BBBBHHII"

    def _parse(self, data: bytes):
        import struct

        reserved, kind, count = struct.unpack_from(self.HEADER, data, 0)
        entries = []
        offset = struct.calcsize(self.HEADER)
        for i in range(count):
            width, height, colours, reserved2, planes, bpp, size, image_offset = (
                struct.unpack_from(self.ENTRY, data, offset)
            )
            entries.append(
                {
                    "width": width,
                    "height": height,
                    "size": size,
                    "offset": image_offset,
                    "bytes": data[image_offset : image_offset + size],
                }
            )
            offset += struct.calcsize(self.ENTRY)
        return reserved, kind, entries

    def test_header_names_an_icon_with_one_entry_per_vendored_size_up_to_256(self):
        vendored = {
            int(path.stem.split("-", 1)[1]): path
            for path in icons.LOGO_DIR.glob("snipux-*.png")
        }
        expected_sizes = sorted(size for size in vendored if size <= 256)

        data = setup_desktop.render_ico()

        reserved, kind, entries = self._parse(data)
        assert reserved == 0
        assert kind == 1  # ICONDIR.idType: 1 means "icon", not "cursor"
        assert [e["width"] for e in entries] == [s if s < 256 else 0 for s in expected_sizes]

    def test_each_entry_is_the_vendored_png_bytes_verbatim(self):
        vendored = {
            int(path.stem.split("-", 1)[1]): path
            for path in icons.LOGO_DIR.glob("snipux-*.png")
            if int(path.stem.split("-", 1)[1]) <= 256
        }

        data = setup_desktop.render_ico()

        _reserved, _kind, entries = self._parse(data)
        for entry, (size, path) in zip(entries, sorted(vendored.items())):
            assert entry["bytes"] == path.read_bytes()

    def test_the_512px_master_is_left_out(self):
        # ICONDIRENTRY's width/height are one byte each (0 meaning 256) --
        # 512 has no representation there.
        data = setup_desktop.render_ico()

        _reserved, _kind, entries = self._parse(data)
        assert all(e["width"] in range(0, 256) for e in entries)
        assert 512 not in [e["width"] for e in entries]

    def test_none_when_no_vendored_png_is_usable(self, monkeypatch, tmp_path):
        monkeypatch.setattr(icons, "LOGO_DIR", tmp_path / "no-such-logo-dir")

        assert setup_desktop.render_ico() is None


class TestRemoveIcons:
    def test_removes_every_installed_size_and_reports_it(self, tmp_path, capsys):
        hicolor_dir = tmp_path / "hicolor"
        setup_desktop.install_icons(hicolor_dir)
        capsys.readouterr()

        result = setup_desktop.remove_icons(hicolor_dir)

        assert result is True
        assert list(hicolor_dir.glob("*/apps/snipux.png")) == []
        out = capsys.readouterr().out
        assert "removed from" in out

    def test_reports_absence_rather_than_failing_when_nothing_was_installed(
        self, tmp_path, capsys
    ):
        hicolor_dir = tmp_path / "hicolor"

        result = setup_desktop.remove_icons(hicolor_dir)

        assert result is False
        out = capsys.readouterr().out
        assert "no icon theme entries were found" in out

    def test_running_it_twice_is_harmless(self, tmp_path):
        hicolor_dir = tmp_path / "hicolor"
        setup_desktop.install_icons(hicolor_dir)

        first = setup_desktop.remove_icons(hicolor_dir)
        second = setup_desktop.remove_icons(hicolor_dir)

        assert first is True
        assert second is False

    def test_one_size_failing_to_remove_does_not_stop_the_others(
        self, tmp_path, monkeypatch, capsys
    ):
        hicolor_dir = tmp_path / "hicolor"
        setup_desktop.install_icons(hicolor_dir)
        capsys.readouterr()
        failing_target = hicolor_dir / "16x16" / "apps" / "snipux.png"

        real_unlink = Path.unlink

        def failing_unlink(self, *args, **kwargs):
            if self == failing_target:
                raise PermissionError("no")
            return real_unlink(self, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", failing_unlink)

        result = setup_desktop.remove_icons(hicolor_dir)

        assert result is True  # at least one other size still got removed
        assert failing_target.exists()
        assert not (hicolor_dir / "32x32" / "apps" / "snipux.png").exists()
        out = capsys.readouterr().out
        assert "Note: could not remove the 16x16 icon" in out
