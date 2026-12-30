"""Short sounds for the race. They are made here from sine waves: no files and no other library are needed."""

import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

RATE = 22050
# name: [(frequency [Hz], seconds), ...], one after the other
SOUNDS = {
    "count": [(440, 0.16)],
    "go": [(880, 0.55)],
    "lap": [(660, 0.07), (990, 0.12)],
    "contact": [(150, 0.10), (95, 0.14)],
    "win": [(523, 0.13), (659, 0.13), (784, 0.13), (1047, 0.50)],
}


def samples(notes) -> np.ndarray:
    """The sound as 16 bit numbers. Every note starts and ends softly, so it does not click."""
    parts = []
    for frequency, seconds in notes:
        t = np.arange(int(RATE * seconds)) / RATE
        tone = np.sin(2 * np.pi * frequency * t) + 0.35 * np.sin(4 * np.pi * frequency * t)
        parts.append(tone * np.minimum(1, t / 0.008) * np.minimum(1, (seconds - t) / 0.05))
    return (np.concatenate(parts) * 0.32 * 32767).astype("<i2")


class Sounds:
    """Plays without waiting. When a computer cannot play sounds, the race goes on in silence."""

    def __init__(self):
        self.on = True
        self._folder = None

    def play(self, name: str):
        """Start a sound; it replaces the one before."""
        if not self.on:
            return
        try:
            path = self._file(name)
            if sys.platform == "win32":
                import winsound
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            elif sys.platform == "darwin":
                subprocess.Popen(["/usr/bin/afplay", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, RuntimeError):
            self.on = False

    def _file(self, name) -> str:
        if self._folder is None:
            self._folder = tempfile.TemporaryDirectory(prefix="amazing-race-", ignore_cleanup_errors=True)
        path = Path(self._folder.name) / f"{name}.wav"
        if not path.exists():
            with wave.open(str(path), "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(RATE)
                f.writeframes(samples(SOUNDS[name]).tobytes())
        return str(path)
