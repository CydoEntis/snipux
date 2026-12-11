"""How many audio tracks a WebM -- a GNOME recording -- holds."""

from pathlib import Path

from snipux.player.tracks import audio_track_count

UNKNOWN = b"\x01\xff\xff\xff\xff\xff\xff\xff"


def _element(ident: bytes, body: bytes, *, size: bytes | None = None) -> bytes:
    """An EBML element, its size written in two bytes unless given."""
    if size is None:
        size = (0x4000 | len(body)).to_bytes(2, "big")
    return ident + size + body


def _track(kind: int) -> bytes:
    return _element(b"\xae", _element(b"\xd7", b"\x01") + _element(b"\x83", bytes([kind])))


def _webm(folder: Path, *kinds: int, segment_size: bytes | None = None) -> Path:
    header = _element(b"\x1a\x45\xdf\xa3", _element(b"\x42\x82", b"webm"))
    info = _element(b"\x15\x49\xa9\x66", _element(b"\x2a\xd7\xb1", b"\x0f\x42\x40"))
    tracks = _element(b"\x16\x54\xae\x6b", b"".join(_track(kind) for kind in kinds))
    cluster = _element(b"\x1f\x43\xb6\x75", b"\0" * 30, size=UNKNOWN)
    segment = _element(b"\x18\x53\x80\x67", info + tracks + cluster, size=segment_size)
    path = folder / "recording.webm"
    path.write_bytes(header + segment)
    return path


class TestAWebm:
    def test_each_audio_track_is_counted_and_the_picture_is_not(self, tmp_path):
        assert audio_track_count(_webm(tmp_path, 1, 2, 2, 2)) == 3

    def test_one_with_one_sound_has_one(self, tmp_path):
        assert audio_track_count(_webm(tmp_path, 1, 2)) == 1

    def test_a_segment_of_unknown_size_is_read_all_the_same(self, tmp_path):
        assert audio_track_count(_webm(tmp_path, 1, 2, 2, 2, segment_size=UNKNOWN)) == 3

    def test_one_cut_short_has_none(self, tmp_path):
        path = _webm(tmp_path, 1, 2, 2, 2)
        path.write_bytes(path.read_bytes()[:30])

        assert audio_track_count(path) == 0
