"""Writes snipux/design/sounds/shutter.wav: two short clicks of filtered
noise, the mirror going up and coming back. Made here, so no licence to carry.
"""

import math
import random
import struct
import wave
from pathlib import Path

RATE = 44100
TARGET = Path(__file__).resolve().parent.parent / "snipux/design/sounds/shutter.wav"


def click(samples: list[float], at: float, seconds: float, level: float) -> None:
    noise = random.Random(int(at * 1000) + 1)
    smooth = 0.0
    for index in range(int(seconds * RATE)):
        fade = math.exp(-6 * index / (seconds * RATE))
        smooth += 0.45 * (noise.uniform(-1, 1) - smooth)
        samples[int(at * RATE) + index] += level * fade * smooth


def main() -> None:
    samples = [0.0] * int(0.16 * RATE)
    click(samples, 0.0, 0.045, 0.9)
    click(samples, 0.075, 0.06, 0.65)
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(TARGET), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(b"".join(
            struct.pack("<h", int(max(-1.0, min(1.0, value)) * 32767)) for value in samples
        ))


if __name__ == "__main__":
    main()
