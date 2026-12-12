"""Stand-ins for what the Windows recording's sound is handed to and heard
by: no test may open a real device or a real recorder."""

from PySide6.QtCore import QObject, Signal

from snipux.recording.windows.sound.convert import FRAME_BYTES


class FakeInput(QObject):
    """A `QAudioBufferInput` that takes `room` buffers at a time."""

    readyToSendAudioBuffer = Signal()

    def __init__(self, room=10**9):
        super().__init__()
        self.room = room
        self.sent = []

    def sendAudioBuffer(self, buffer):
        if self.room <= 0:
            return False
        self.room -= 1
        self.sent.append(bytes(buffer.constData()[:buffer.byteCount()].tobytes()))
        return True

    def frames(self):
        return sum(len(pcm) for pcm in self.sent) // FRAME_BYTES


class FakeListener:
    """Stands where the listening thread would be."""

    def __init__(self):
        self.started = self.stopped = False
        self.deaf_seconds = None
        self.has_heard = True
        self.on_stop = lambda: None

    def start(self):
        self.started = True

    def stop(self, wait_seconds):
        self.stopped = True
        self.on_stop()

    def is_deaf(self):
        return self.deaf_seconds is not None

    def deaf_for(self):
        return self.deaf_seconds or 0.0

    def reason(self):
        return "no output"
