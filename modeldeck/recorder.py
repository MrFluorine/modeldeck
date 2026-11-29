"""Microphone recording to a WAV file, using sounddevice (PortAudio): macOS, Windows, Linux.

Records 16 kHz mono 16-bit (what speech models expect); falls back to the device's own rate if needed.
The audio callback runs on PortAudio's thread, so it only appends bytes and tracks the level.
"""
import array
import math
import threading
import time
import wave

try:
    import sounddevice as sd
except Exception as e:          # PortAudio missing (some Linux setups) or not installed
    sd = None
    IMPORT_ERROR = str(e)
else:
    IMPORT_ERROR = ""

MAX_SECONDS = 120


class Recorder:
    def __init__(self):
        self.stream, self.rate = None, 16000
        self._chunks, self._lock = [], threading.Lock()
        self.level, self.peak, self.started = 0.0, 0, 0.0

    @staticmethod
    def available():
        if sd is None:
            return False, f"Microphone support is not available: {IMPORT_ERROR}"
        try:
            sd.query_devices(kind="input")
            return True, ""
        except Exception as e:
            return False, f"No microphone found ({e})."

    def start(self):
        ok, msg = self.available()
        if not ok:
            raise RuntimeError(msg)
        self._chunks, self.level, self.peak = [], 0.0, 0
        try:
            sd.check_input_settings(samplerate=16000, channels=1, dtype="int16")
            self.rate = 16000
        except Exception:
            self.rate = int(sd.query_devices(kind="input")["default_samplerate"])
        self.stream = sd.RawInputStream(samplerate=self.rate, channels=1, dtype="int16", callback=self._callback)
        self.stream.start()
        self.started = time.time()

    def _callback(self, data, frames, time_info, status):
        b = bytes(data)
        samples = array.array("h", b)
        if samples:
            peak = max(abs(min(samples)), abs(max(samples)))
            self.peak = max(self.peak, peak)
            rms = math.sqrt(sum(s * s for s in samples[::4]) / max(1, len(samples[::4])))
            self.level = min(1.0, rms / 6000)
        with self._lock:
            self._chunks.append(b)

    @property
    def seconds(self):
        return time.time() - self.started if self.stream else 0.0

    @property
    def recording(self):
        return self.stream is not None

    def stop(self, path=None):
        """Stop; write a WAV to `path` (if given). Returns (path, duration_s, silent: bool)."""
        if self.stream is None:
            return None, 0.0, True
        try:
            self.stream.stop()
            self.stream.close()
        finally:
            self.stream = None
        with self._lock:
            data = b"".join(self._chunks)
            self._chunks = []
        duration = len(data) / 2 / self.rate
        silent = self.peak < 60            # about -55 dBFS: nothing (or permission denied, which gives zeros)
        if path:
            write_wav(path, data, self.rate)
        return path, duration, silent

    def cancel(self):
        self.stop(None)


def write_wav(path, pcm16: bytes, rate: int, channels: int = 1):
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm16)
    return path
