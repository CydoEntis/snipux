"""The pieces a replay made of pieces keeps, and which make the last N
minutes."""

from pathlib import Path

import pytest

from snipux.replay.join import concat_list, join_command, join_pieces
from snipux.replay.ring import Segment, SegmentRing, Tail
from snipux.replay import ReplayError


def _ring(keep, lengths, removed=None):
    removed = [] if removed is None else removed
    ring = SegmentRing(keep, remove=removed.append)
    for number, seconds in enumerate(lengths, 1):
        ring.add(Segment(Path(f"piece-{number}"), seconds))
    return ring, removed


class TestKeeping:
    def test_nothing_goes_before_the_buffer_is_full(self):
        ring, removed = _ring(60, [20, 20, 20])

        assert removed == []
        assert ring.buffered_seconds == 60

    def test_the_oldest_goes_once_the_rest_cover_the_buffer(self):
        ring, removed = _ring(60, [20, 20, 20, 20])

        assert removed == [Path("piece-1")]
        assert [s.path.name for s in ring.segments] == ["piece-2", "piece-3", "piece-4"]

    def test_a_piece_still_partly_needed_stays(self):
        ring, removed = _ring(50, [20, 20, 20])

        assert removed == []
        assert ring.buffered_seconds == 50

    def test_a_long_run_keeps_only_enough(self):
        ring, removed = _ring(60, [20] * 30)

        assert len(ring.segments) == 3
        assert len(removed) == 27

    def test_clear_deletes_every_piece(self):
        ring, removed = _ring(60, [20, 20])
        ring.clear()

        assert removed == [Path("piece-1"), Path("piece-2")]
        assert ring.buffered_seconds == 0


class TestTheLastMinutes:
    def test_the_newest_pieces_from_inside_the_first(self):
        ring, _ = _ring(3600, [20] * 10)

        tail = ring.last(50)

        assert [s.path.name for s in tail.segments] == ["piece-8", "piece-9", "piece-10"]
        assert tail.inpoint == pytest.approx(10)
        assert tail.seconds == pytest.approx(50)

    def test_more_than_is_kept_is_all_of_it(self):
        ring, _ = _ring(60, [20, 20, 20])

        tail = ring.last(600)

        assert len(tail.segments) == 3
        assert tail.inpoint == 0

    def test_whole_pieces_need_no_inpoint(self):
        ring, _ = _ring(3600, [20] * 6)

        assert ring.last(60).inpoint == 0


class TestJoining:
    def test_the_list_starts_inside_the_first_piece(self, tmp_path):
        tail = Tail((Segment(tmp_path / "a.webm", 20), Segment(tmp_path / "b.webm", 20)), 5)

        listing = concat_list(tail).splitlines()

        assert listing[0] == f"file '{(tmp_path / 'a.webm').resolve()}'"
        assert listing[1] == "inpoint 5.000"
        assert listing[2] == f"file '{(tmp_path / 'b.webm').resolve()}'"

    def test_a_quote_in_a_name_is_escaped(self, tmp_path):
        tail = Tail((Segment(tmp_path / "it's.mp4", 20),), 0)

        assert "it'\\''s.mp4" in concat_list(tail)

    def test_every_stream_is_copied(self):
        command = join_command("ffmpeg", Path("list.txt"), Path("out.mp4"))

        assert command[command.index("-map") + 1] == "0"
        assert command[command.index("-c") + 1] == "copy"
        assert command[-1] == "out.mp4"

    def test_a_failed_join_says_why(self, tmp_path):
        class Result:
            returncode = 1
            stderr = "Invalid data found"

        tail = Tail((Segment(tmp_path / "a.mp4", 20),), 0)

        with pytest.raises(ReplayError, match="Invalid data"):
            join_pieces("ffmpeg", tail, tmp_path / "out.mp4", run=lambda *a, **k: Result())
        assert not (tmp_path / "out.mp4.pieces.txt").exists()
