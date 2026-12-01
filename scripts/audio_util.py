"""Tiny audio helpers (numpy + stdlib wave). All audio is mono float32 at SR."""
import os
import subprocess
import tempfile
import wave

import numpy as np

SR = 44100


def write_wav(path, x, sr=SR):
    x = np.clip(np.asarray(x, np.float32), -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767).astype("<i2").tobytes())


def read_audio(path, sr=SR):
    """Decode any audio/video file to mono float32 via ffmpeg."""
    with tempfile.TemporaryDirectory() as td:
        tmp = os.path.join(td, "a.wav")
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-vn", "-ac", "1",
                            "-ar", str(sr), "-c:a", "pcm_s16le", tmp])
        if r.returncode != 0 or not os.path.exists(tmp):
            return np.zeros(0, np.float32)
        with wave.open(tmp, "rb") as w:
            data = w.readframes(w.getnframes())
    return np.frombuffer(data, "<i2").astype(np.float32) / 32768.0


def normalize(x, peak=0.9):
    m = np.max(np.abs(x)) if len(x) else 0
    return x * (peak / m) if m > 1e-6 else x


def rms_frames(x, sr=SR, hop=0.02):
    n = int(sr * hop)
    if len(x) < n:
        return np.zeros(0)
    k = len(x) // n
    fr = x[:k * n].reshape(k, n)
    return np.sqrt((fr ** 2).mean(1) + 1e-12)


def db(x):
    return 20 * np.log10(np.maximum(x, 1e-9))
