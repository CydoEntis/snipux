import wave

from snipux import setup_desktop
from snipux.app.snip import shutter


class FakeEffect:
    def __init__(self):
        self.plays = 0

    def play(self):
        self.plays += 1


def _faked(monkeypatch, enabled):
    effect = FakeEffect()
    monkeypatch.setattr(setup_desktop, "load_shutter_sound", lambda: enabled)
    monkeypatch.setattr(shutter, "_load_effect", lambda: effect)
    return effect


def test_silent_unless_turned_on(monkeypatch):
    effect = _faked(monkeypatch, False)
    shutter.Shutter().play()
    assert effect.plays == 0


def test_plays_once_a_snip_when_on(monkeypatch):
    effect = _faked(monkeypatch, True)
    subject = shutter.Shutter()
    subject.play()
    subject.play()
    assert effect.plays == 2


def test_off_by_default_and_remembered(tmp_path):
    assert setup_desktop.load_shutter_sound(tmp_path) is False
    setup_desktop.save_shutter_sound(True, tmp_path)
    assert setup_desktop.load_shutter_sound(tmp_path) is True


def test_the_bundled_sound_is_a_short_wav():
    with wave.open(str(shutter.SOUND_PATH)) as file:
        assert 0 < file.getnframes() / file.getframerate() < 0.5
