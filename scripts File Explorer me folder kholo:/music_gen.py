"""Synthesize a quiet dramatic music bed (original, royalty-free by construction).

Simple chord-pad + bass pulse + sparse pluck melody, rendered with numpy and
written as a WAV. Used under narration at low volume (cartoon engine sidechain
ducking handles the rest). No samples, no copyrighted audio.
"""
import hashlib
import wave
from pathlib import Path

import numpy as np

# Am - F - C - G progression: (bass root Hz, [pad chord Hz...])
_PROG = [
    (110.00, [220.00, 261.63, 329.63]),   # Am
    (87.31, [174.61, 220.00, 261.63]),    # F
    (130.81, [261.63, 329.63, 392.00]),   # C
    (98.00, [196.00, 246.94, 293.66]),    # G
]
_PLUCK_NOTES = [440.00, 523.25, 587.33, 659.25, 783.99]


def make_music(duration: float, dest, seed_text: str = "") -> Path:
    sr = 44100
    n = max(1, int(duration * sr))
    t = np.arange(n) / sr
    bar = 4.0
    bar_idx = (t // bar).astype(int) % 4
    in_bar = (t % bar) / bar
    # smooth pad envelope per bar
    env = np.sin(np.pi * np.clip(in_bar, 0, 1)) ** 0.7
    pad = np.zeros(n)
    bass_freq = np.zeros(n)
    for ci, (root, chord) in enumerate(_PROG):
        mask = bar_idx == ci
        bass_freq[mask] = root
        for f in chord:
            pad[mask] += (np.sin(2 * np.pi * f * t[mask])
                          + 0.4 * np.sin(2 * np.pi * 2 * f * t[mask])
                          + 0.15 * np.sin(2 * np.pi * 3 * f * t[mask]))
    pad /= 3.0
    # bass pulse: eighth-note beats with decay
    beat_phase = (t % 0.5) / 0.5
    bass = np.sin(2 * np.pi * bass_freq * t) * np.exp(-2.5 * beat_phase)
    out = pad * env[None].repeat(1) * 0.5 + bass * 0.35
    # sparse pluck melody (deterministic per title)
    rng = np.random.default_rng(int(hashlib.sha256(seed_text.encode()).hexdigest()[:8], 16))
    note_len = int(0.45 * sr)
    tt = np.arange(note_len) / sr
    decay = np.exp(-6 * tt)
    pos = int(0.5 * sr)
    while pos + note_len < n:
        if rng.random() < 0.45:
            f = _PLUCK_NOTES[int(rng.integers(0, len(_PLUCK_NOTES)))]
            out[pos:pos + note_len] += np.sin(2 * np.pi * f * tt) * decay * 0.22
        pos += int(0.5 * sr)
    peak = np.max(np.abs(out)) or 1.0
    out = out / peak * 0.55
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    pcm = (out * 32767).astype("<i2")
    with wave.open(str(dest), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return dest
