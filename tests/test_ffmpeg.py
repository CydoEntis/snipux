"""`snipux.ffmpeg`: finding the system ffmpeg and what it can do for a
recording, without ever running a real one."""

from unittest.mock import Mock

import pytest

from snipux import ffmpeg

DEVICES = """Devices:
 D. = Demuxing supported
 .E = Muxing supported
 --
 DE alsa            ALSA audio output
 DE pulse           Pulse audio output
  E sdl,sdl2        SDL2 output device
"""
ENCODERS = """Encoders:
 A....D libopus              libopus Opus (codec opus)
 A....D libvorbis            libvorbis (codec vorbis)
"""


@pytest.fixture
def probing(monkeypatch):
    """Unprobed, on a machine whose ffmpeg answers with `listings`."""
    ffmpeg.reset()
    listings = {"-devices": DEVICES, "-encoders": ENCODERS}
    run = Mock(side_effect=lambda command, **_: Mock(stdout=listings[command[-1]]))
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg.subprocess, "run", run)
    return listings, run


def test_no_ffmpeg_on_the_path_is_none(monkeypatch):
    ffmpeg.reset()
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda name: None)

    assert ffmpeg.probe() is None


def test_an_ffmpeg_with_pulse_and_opus_records_sound(probing):
    capabilities = ffmpeg.probe()

    assert capabilities.binary == "/usr/bin/ffmpeg"
    assert capabilities.records_sound is True


def test_pulse_that_only_writes_is_no_way_to_record(probing):
    listings, _run = probing
    listings["-devices"] = DEVICES.replace(" DE pulse", "  E pulse")

    assert ffmpeg.probe().records_sound is False


def test_no_opus_encoder_is_no_sound(probing):
    listings, _run = probing
    listings["-encoders"] = ENCODERS.replace("libopus", "libfoo")

    capabilities = ffmpeg.probe()

    assert capabilities is not None and capabilities.records_sound is False


def test_an_ffmpeg_that_will_not_answer_is_none(monkeypatch):
    ffmpeg.reset()
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg.subprocess, "run", Mock(side_effect=OSError("exec format error")))

    assert ffmpeg.probe() is None


def test_it_is_probed_once_per_process(probing):
    _listings, run = probing

    ffmpeg.probe()
    ffmpeg.probe()

    assert run.call_count == 2  # -devices and -encoders, once each


class TestWhichFfmpeg:
    """The one a download carries comes first, then the PATH's."""

    @staticmethod
    def _carried(bundle, name="ffmpeg.exe"):
        folder = bundle / ffmpeg.BUNDLED_FOLDER
        folder.mkdir(parents=True)
        (folder / name).write_bytes(b"MZ")
        return str(folder / name)

    def test_the_bundles_own_comes_before_the_paths(self, tmp_path):
        carried = self._carried(tmp_path)

        assert ffmpeg.find_binary(lambda name: "/usr/bin/ffmpeg", str(tmp_path)) == carried

    def test_the_linux_name_is_found_too(self, tmp_path):
        carried = self._carried(tmp_path, "ffmpeg")

        assert ffmpeg.find_binary(lambda name: None, str(tmp_path)) == carried

    def test_a_bundle_without_one_falls_back_to_the_path(self, tmp_path):
        (tmp_path / ffmpeg.BUNDLED_FOLDER).mkdir()

        assert ffmpeg.find_binary(lambda name: "/usr/bin/ffmpeg", str(tmp_path)) == "/usr/bin/ffmpeg"

    def test_neither_is_none(self, tmp_path):
        assert ffmpeg.find_binary(lambda name: None, str(tmp_path)) is None

    def test_a_copy_that_is_not_a_bundle_asks_the_path(self, monkeypatch):
        monkeypatch.delattr(ffmpeg.sys, "_MEIPASS", raising=False)

        assert ffmpeg.bundled_binary() is None
        assert ffmpeg.find_binary(lambda name: "/usr/bin/ffmpeg") == "/usr/bin/ffmpeg"

    def test_the_bundle_is_this_processs_own_by_default(self, monkeypatch, tmp_path):
        carried = self._carried(tmp_path)
        monkeypatch.setattr(ffmpeg.sys, "_MEIPASS", str(tmp_path), raising=False)

        assert ffmpeg.find_binary(lambda name: None) == carried

    def test_the_probe_asks_the_carried_one(self, probing, monkeypatch, tmp_path):
        carried = self._carried(tmp_path)
        monkeypatch.setattr(ffmpeg.sys, "_MEIPASS", str(tmp_path), raising=False)
        _listings, run = probing

        assert ffmpeg.probe().binary == carried
        assert all(call.args[0][0] == carried for call in run.call_args_list)
