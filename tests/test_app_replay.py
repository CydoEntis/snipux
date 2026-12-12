"""Instant replay in the resident app: starting and stopping the buffer,
giving way to a recording, and saving -- with the buffer, the geometry and
the export faked. Nothing records."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QRect, QRectF, QSize
from PySide6.QtWidgets import QApplication

from snipux import setup_desktop
from snipux.app.replay.buffering import Buffering
from snipux.app.replay.chooser import Choice
from snipux.app.replay.finishing import ReplayFinisher
from snipux.app.replay.lengths import clock, keep_label, length_choices
from snipux.app.replay.runner import BufferRunner
from snipux.app.replay.saving import ReplaySaving
from snipux.replay import Joined, ReplayBuffer, ReplayTarget, Snapshot


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


class _Notices:
    def __init__(self):
        self.said = []

    def say(self, message, picture=None):
        self.said.append(message)

    warn = say


class _Buffer(ReplayBuffer):
    off_thread = False

    def __init__(self, *, clashes=True, available=True):
        self.clashes_with_recording = clashes
        self.available = available
        self.calls = []
        self.segment_seconds = 20

    def name(self):
        return "fake"

    def is_available(self):
        return self.available

    def unavailable_reason(self):
        return None if self.available else "no recorder here"

    def start(self, settings, target, folder):
        self.calls.append(("start", settings.keep_seconds))

    def is_running(self):
        return True

    def buffered_seconds(self):
        return 90.0

    def hold(self):
        self.calls.append("hold")

    def release(self):
        self.calls.append("release")

    def snapshot(self):
        self.calls.append("snapshot")
        return self.made_snapshot

    def join(self, snapshot, seconds):
        self.calls.append(("join", seconds))
        return Joined(snapshot.files[0], 0.0)

    def stop(self):
        self.calls.append("stop")


def _buffering(tmp_path, buffer):
    emptied = []
    buffering = Buffering(
        lambda: None, _Notices(), make_buffer=lambda _registry: buffer,
        make_runner=lambda _off: BufferRunner(False),
        folder=lambda: tmp_path / "buffer", empty=lambda: emptied.append(True),
    )
    return buffering, emptied


class TestLengths:
    def test_a_short_buffer_offers_only_all(self):
        assert length_choices(45) == [(45, "All (0:45)")]

    def test_choices_up_to_what_is_buffered(self):
        assert [seconds for seconds, _ in length_choices(400)] == [60, 180, 300, 400]

    def test_a_choice_too_close_to_all_is_left_out(self):
        assert [seconds for seconds, _ in length_choices(1805)][-2:] == [900, 1805]

    def test_a_full_hour(self):
        labels = [label for _seconds, label in length_choices(3600)]

        assert labels == ["1 min", "3 min", "5 min", "10 min", "15 min", "30 min", "All (1:00:00)"]

    def test_lengths_read(self):
        assert clock(65) == "1:05"
        assert keep_label(30) == "30 s" and keep_label(2700) == "45 min"


class TestBuffering:
    def test_nothing_runs_until_it_is_turned_on(self, tmp_path):
        buffer = _Buffer()
        buffering, _emptied = _buffering(tmp_path, buffer)

        buffering.apply_settings()

        assert buffer.calls == [] and not buffering.is_on

    def test_turned_on_it_starts_with_what_settings_say(self, tmp_path):
        setup_desktop.save_replay_enabled(True)
        setup_desktop.save_replay_keep(300)
        buffer = _Buffer()
        buffering, _emptied = _buffering(tmp_path, buffer)
        changes = []
        buffering.changed.connect(lambda: changes.append(buffering.is_on))

        buffering.apply_settings()

        assert buffer.calls == [("start", 300)]
        assert changes == [True]

    def test_turned_off_the_buffer_is_deleted(self, tmp_path):
        setup_desktop.save_replay_enabled(True)
        buffer = _Buffer()
        buffering, emptied = _buffering(tmp_path, buffer)
        buffering.apply_settings()
        emptied.clear()

        setup_desktop.save_replay_enabled(False)
        buffering.apply_settings()

        assert buffer.calls[-1] == "stop"
        assert emptied == [True]
        assert not buffering.is_on

    def test_one_that_cannot_run_says_why(self, tmp_path):
        setup_desktop.save_replay_enabled(True)
        buffering, _emptied = _buffering(tmp_path, _Buffer(available=False))

        buffering.apply_settings()

        assert not buffering.is_on
        assert "no recorder here" in buffering._notices.said[0]

    def test_it_gives_way_to_a_recording_that_would_clash(self, tmp_path):
        setup_desktop.save_replay_enabled(True)
        buffer = _Buffer(clashes=True)
        buffering, _emptied = _buffering(tmp_path, buffer)
        buffering.start()

        buffering.hold()
        buffering.release()

        assert buffer.calls[1:] == ["hold", "release"]

    def test_gpu_screen_recorder_goes_on_beside_one(self, tmp_path):
        buffer = _Buffer(clashes=False)
        buffering, _emptied = _buffering(tmp_path, buffer)
        buffering.start()

        buffering.hold()
        buffering.release()

        assert buffer.calls == [("start", 1800)]


def _snapshot(tmp_path, seconds=(20.0, 20.0, 20.0)):
    folder = tmp_path / "saving-1"
    folder.mkdir()
    files = []
    for number, _ in enumerate(seconds):
        path = folder / f"piece-{number}.mp4"
        path.write_bytes(b"x")
        files.append(path)
    target = ReplayTarget(QRectF(0, 0, 1920, 1080), (1920, 1080))
    return Snapshot(files, list(seconds), folder, "mp4", target)


class _Finisher:
    def __init__(self):
        self.asked = []

    def finish(self, joined, snapshot, window, destination, then):
        self.asked.append((joined, window, destination))
        destination.write_bytes(b"replay")
        then(destination, None)

    def cancel(self):
        pass


class _Chooser:
    def __init__(self, choice):
        self.choice = choice
        self.asked = []

    def ask(self, buffered, why_not, then):
        self.asked.append((buffered, why_not))
        then(self.choice)

    def close(self):
        pass


def _saving(tmp_path, *, window=None, choice=None):
    setup_desktop.save_replay_enabled(True)
    setup_desktop.save_replay_folder(str(tmp_path / "Replays"))
    buffer = _Buffer()
    buffer.made_snapshot = _snapshot(tmp_path)
    buffering, _emptied = _buffering(tmp_path, buffer)
    buffering.start()
    landed = []
    landing = SimpleNamespace(land=lambda path, seconds, open_it: landed.append((path, seconds, open_it)))
    geometry = SimpleNamespace(active_window=lambda: window)
    saving = ReplaySaving(
        buffering, geometry, _Notices(), landing,
        chooser=_Chooser(choice), finisher=_Finisher(),
    )
    return saving, buffer, landed


class TestSaving:
    def test_off_it_says_how_to_turn_it_on(self, tmp_path):
        buffering, _ = _buffering(tmp_path, _Buffer())
        notices = _Notices()
        saving = ReplaySaving(buffering, SimpleNamespace(), notices, SimpleNamespace())

        saving.save()

        assert "Instant replay is off" in notices.said[0]

    def test_just_save_takes_all_of_it_at_once(self, tmp_path):
        saving, buffer, landed = _saving(tmp_path)

        saving.save()

        assert ("join", 60) in buffer.calls
        path, seconds, open_it = landed[0]
        assert path.parent == tmp_path / "Replays" and path.suffix == ".mp4"
        assert seconds == 60 and open_it is False
        assert saving.finisher.asked[0][1] is None
        assert not (tmp_path / "saving-1").exists()

    def test_save_and_open(self, tmp_path):
        setup_desktop.save_replay_after("open")
        saving, _buffer, landed = _saving(tmp_path)

        saving.save()

        assert landed[0][2] is True

    def test_ask_offers_what_is_buffered_and_takes_the_choice(self, tmp_path):
        setup_desktop.save_replay_after("ask")
        window = ("Editor", QRectF(10, 10, 400, 300))
        saving, buffer, landed = _saving(tmp_path, window=window, choice=Choice(30, True))

        saving.save()

        assert saving.chooser.asked == [(60.0, "")]
        assert ("join", 30) in buffer.calls
        assert saving.finisher.asked[0][1] == QRectF(10, 10, 400, 300)
        assert landed[0][1] == 30

    def test_no_window_known_greys_the_choice(self, tmp_path):
        setup_desktop.save_replay_after("ask")
        saving, _buffer, _landed = _saving(tmp_path, choice=None)

        saving.save()

        assert saving.chooser.asked[0][1] != ""

    def test_cancel_saves_nothing_and_drops_the_snapshot(self, tmp_path):
        setup_desktop.save_replay_after("ask")
        saving, buffer, landed = _saving(tmp_path, choice=None)

        saving.save()

        assert landed == [] and not any(call[0] == "join" for call in buffer.calls if isinstance(call, tuple))
        assert not (tmp_path / "saving-1").exists()
        assert not saving.busy


class TestFinishing:
    def _finish(self, tmp_path, joined, window, *, size=QSize(1920, 1080)):
        snapshot = _snapshot(tmp_path)
        made, moved, told = [], [], []
        footage = SimpleNamespace(duration=60.0, fps=30.0, size=size, has_sound=True)

        class _Signals:
            def connect(self, slot):
                pass

        def exporter(source, destination, state, crop, footage):
            made.append((state.start, state.end, crop))
            return SimpleNamespace(finished=_Signals(), failed=_Signals(), start=lambda: None)

        finisher = ReplayFinisher(
            read=lambda path: footage, exporter=exporter,
            move=lambda source, destination: moved.append(destination),
        )
        finisher.finish(joined, snapshot, window, tmp_path / "out.mp4", lambda *a: told.append(a))
        return made, moved, told

    def test_all_of_the_screen_is_only_moved(self, tmp_path):
        made, moved, told = self._finish(tmp_path, Joined(tmp_path / "j.mp4", 0.3), None)

        assert made == [] and moved == [tmp_path / "out.mp4"]
        assert told == [(tmp_path / "out.mp4", None)]

    def test_more_than_asked_is_trimmed_from_the_start(self, tmp_path):
        made, moved, _told = self._finish(tmp_path, Joined(tmp_path / "j.mp4", 40.0), None)

        assert made == [(40.0, 60.0, None)] and moved == []

    def test_a_window_is_cropped_in_the_videos_pixels(self, tmp_path):
        window = QRectF(100, 100, 400, 300)

        made, _moved, _told = self._finish(tmp_path, Joined(tmp_path / "j.mp4", 0.0), window)

        assert made == [(0.0, 60.0, QRect(100, 100, 400, 300))]

    def test_a_window_off_the_recording_is_the_whole_screen(self, tmp_path):
        window = QRectF(5000, 100, 400, 300)

        made, moved, _told = self._finish(tmp_path, Joined(tmp_path / "j.mp4", 0.0), window)

        assert made == [] and moved == [tmp_path / "out.mp4"]
