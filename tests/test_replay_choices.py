"""Instant replay's settings: what is stored, what it is read back as, and
the sizes, bitrates and disk they come to."""

import pytest

from snipux import setup_desktop
from snipux.config import replay as stored
from snipux.replay.choices import (
    ReplaySettings,
    estimate_bytes,
    output_size,
    video_kbps,
)


class TestDefaults:
    def test_it_is_off_until_turned_on(self, tmp_path):
        assert setup_desktop.load_replay_enabled(tmp_path) is False

    def test_what_a_fresh_install_keeps(self, tmp_path):
        assert setup_desktop.load_replay_keep(tmp_path) == 1800
        assert setup_desktop.load_replay_resolution(tmp_path) == "1080"
        assert setup_desktop.load_replay_frame_rate(tmp_path) == 30
        assert setup_desktop.load_replay_quality(tmp_path) == "medium"
        assert setup_desktop.load_replay_sound(tmp_path) == "system"
        assert setup_desktop.load_replay_monitor(tmp_path) == ""
        assert setup_desktop.load_replay_after(tmp_path) == "save"

    def test_old_replays_are_kept_unless_asked(self, tmp_path):
        assert setup_desktop.load_replay_cleanup(tmp_path) is False
        assert setup_desktop.load_replay_cleanup_days(tmp_path) == 30

    def test_saves_go_to_a_subfolder_of_the_recordings(self, tmp_path):
        setup_desktop.save_recording_folder(tmp_path / "videos", tmp_path)

        assert setup_desktop.load_replay_folder(tmp_path) == tmp_path / "videos" / "Replays"

    def test_the_save_shortcut_starts_unset(self, tmp_path):
        assert setup_desktop.load_replay_shortcut(tmp_path) is None


class TestLimits:
    @pytest.mark.parametrize("seconds", [30, 60, 180, 300, 600, 900, 1800, 2700, 3600])
    def test_every_offered_length_is_kept(self, tmp_path, seconds):
        setup_desktop.save_replay_keep(seconds, tmp_path)

        assert setup_desktop.load_replay_keep(tmp_path) == seconds

    @pytest.mark.parametrize("seconds", [7200, 0, -60, 45, True, "1800"])
    def test_anything_else_is_the_default(self, tmp_path, seconds):
        setup_desktop.save_replay_keep(1800, tmp_path)
        from snipux.config import store

        store.write("replay_keep", seconds, tmp_path)

        assert setup_desktop.load_replay_keep(tmp_path) == 1800

    def test_an_hour_is_the_most(self):
        assert max(stored.KEEP_CHOICES) == 3600

    def test_a_frame_rate_not_offered_is_30(self, tmp_path):
        from snipux.config import store

        store.write("replay_frame_rate", 144, tmp_path)

        assert setup_desktop.load_replay_frame_rate(tmp_path) == 30

    def test_cleanup_days_are_one_of_the_three(self, tmp_path):
        from snipux.config import store

        store.write("replay_cleanup_days", 0, tmp_path)

        assert setup_desktop.load_replay_cleanup_days(tmp_path) == 30

    def test_a_corrupt_record_of_saves_is_empty(self, tmp_path):
        from snipux.config import store

        store.write("saved_replays", ["nonsense"], tmp_path)

        assert setup_desktop.load_saved_replays(tmp_path) == {}


class TestSizes:
    def test_1080p_of_a_4k_screen(self):
        assert output_size("1080", (3840, 2160)) == (1920, 1080)

    def test_never_larger_than_the_screen(self):
        assert output_size("1080", (1280, 720)) == (1280, 720)

    def test_native_is_the_screen_made_even(self):
        assert output_size("native", (2561, 1441)) == (2560, 1440)

    def test_the_shape_is_kept(self):
        assert output_size("720", (3440, 1440)) == (1720, 720)


class TestDisk:
    def test_bitrates_at_1080p30(self):
        size = (1920, 1080)
        assert [video_kbps(q, 30, size) for q in ("low", "medium", "high")] == [
            3000, 6000, 12000
        ]

    def test_sixty_frames_is_half_again(self):
        assert video_kbps("medium", 60, (1920, 1080)) == 9000

    def test_a_small_size_still_takes_a_quarter(self):
        assert video_kbps("medium", 30, (640, 360)) == 1500

    def test_the_default_half_hour(self):
        # (6000 + 128) kbps for 30 minutes and one 20 s piece more.
        estimate = estimate_bytes(ReplaySettings(), (1920, 1080))

        assert estimate == 6128 * 1000 // 8 * 1820
        assert 1.3e9 < estimate < 1.5e9

    def test_both_sounds_are_three_tracks(self):
        quiet = estimate_bytes(ReplaySettings(sound="off"), (1920, 1080))
        both = estimate_bytes(ReplaySettings(sound="both"), (1920, 1080))

        assert both - quiet == 3 * 128 * 1000 // 8 * 1820
