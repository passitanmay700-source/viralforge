"""Procedural horror score, SFX, and narration mixer (numpy only, royalty-free).

Produces a stereo 44.1 kHz 16-bit WAV matched to the reference loudness
(~ -16.5 dB mean / -1.3 dB peak), with sample-accurate narration placement,
sidechain ducking, demonic entity voice processing, and cut-synced impacts.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100
RNG = np.random.default_rng(20261231)


def lowpass(x: np.ndarray, fc) -> np.ndarray:
    n = len(x)
    pad = min(SR // 2, max(64, n // 20))
    xp = np.concatenate([np.zeros(pad), x, np.zeros(pad)])
    f = np.fft.rfftfreq(len(xp), 1.0 / SR)
    fc_arr = np.asarray(fc, dtype=np.float64)
    if fc_arr.ndim == 0:
        fcv = max(float(fc_arr), 1.0)
        h = np.fft.irfft(np.fft.rfft(xp) / (1.0 + (f / fcv) ** 4), len(xp))
        return h[pad:-pad]
    # Time-varying cutoff (e.g. swept whoosh): crossfade a bank of static lowpass filters
    if fc_arr.size != n:
        fc_arr = np.interp(np.linspace(0.0, 1.0, n), np.linspace(0.0, 1.0, fc_arr.size), fc_arr.ravel())
    centers = np.geomspace(80.0, 18000.0, 10)
    pos = np.interp(np.log(np.clip(fc_arr, 80.0, 18000.0)), np.log(centers), np.arange(len(centers)))
    X = np.fft.rfft(xp)
    out = np.zeros(n, dtype=np.float64)
    for i, c in enumerate(centers):
        w_band = np.clip(1.0 - np.abs(pos - i), 0.0, 1.0)
        if not np.any(w_band > 1e-6):
            continue
        h = np.fft.irfft(X / (1.0 + (f / c) ** 4), len(xp))[pad:-pad]
        out += h * w_band
    return out


def highpass(x: np.ndarray, fc: float) -> np.ndarray:
    return x - lowpass(x, fc)


def _place(buf: np.ndarray, sig: np.ndarray, t0: float, gain: float = 1.0, pan: float = 0.0):
    start = int(round(t0 * SR))
    if sig.ndim == 1:
        l = np.cos((pan + 1) * np.pi / 4)
        r = np.sin((pan + 1) * np.pi / 4)
        sig = np.stack([sig * l, sig * r], axis=-1)
    if start < 0:
        sig = sig[-start:]
        start = 0
    end = min(len(buf), start + len(sig))
    if end > start:
        buf[start:end] += sig[: end - start] * gain


def _boom(dur=1.5, base=78.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = base * np.exp(-t * 5.5) + 31.0
    ph = np.cumsum(2.0 * np.pi * f / SR)
    body = np.sin(ph) * np.exp(-t * 3.0)
    sub = np.sin(2 * np.pi * 36 * t) * np.exp(-t * 4.5) * 0.5
    click = lowpass(RNG.standard_normal(n), 420.0) * np.exp(-t * 55.0) * 2.4
    tail = lowpass(RNG.standard_normal(n), 160.0) * np.exp(-t * 2.8) * 0.35
    return np.tanh((body + sub + click + tail) * 1.6) * 0.85


def _stinger(dur=1.5):
    n = int(dur * SR)
    t = np.arange(n) / SR
    freqs = [1174.7, 1244.5, 1396.9, 1661.2, 1864.7, 2489.0]
    sig = np.zeros(n)
    vib = 1.0 + 0.018 * np.sin(2 * np.pi * 31 * t) + 0.03 * np.exp(-t * 20)
    for i, fr in enumerate(freqs):
        ph = np.cumsum(2 * np.pi * fr * vib / SR) + i * 1.1
        sig += np.sin(ph) / len(freqs)
    attack = np.minimum(1.0, t / 0.006)
    env = attack * np.exp(-t * 3.6)
    noise = highpass(RNG.standard_normal(n), 2500.0) * np.exp(-t * 9.0) * 0.55
    return np.tanh((sig * env + noise) * 1.4) * 0.7


def _riser(dur=2.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    u = np.clip(t / max(dur, 1e-3), 0, 1)
    f = 110.0 * (7.5 ** u)  # exponential pitch sweep
    ph = np.cumsum(2 * np.pi * f / SR)
    tone = (np.sin(ph) + 0.45 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph)) / 1.7
    noise = highpass(RNG.standard_normal(n), 400 + 1800 * u) if False else RNG.standard_normal(n)
    noise = highpass(noise, 700.0)
    noise = lowpass(noise, 6000.0)
    env = (u ** 2.4)
    out = (tone * 0.6 + noise * 0.45) * env
    fade_end = np.minimum(1.0, (dur - t) / 0.015)
    return np.tanh(out * 1.6) * fade_end * 0.6


def _whoosh(dur=0.75):
    n = int(dur * SR)
    t = np.arange(n) / SR
    u = t / dur
    noise = RNG.standard_normal(n)
    sig = lowpass(noise, 1400 + 2600 * np.sin(np.pi * u)) - lowpass(noise, 280.0)
    env = np.sin(np.pi * u) ** 2
    return (sig * env).astype(np.float64) * 0.8


def _flatline(dur=1.45):
    n = int(dur * SR)
    t = np.arange(n) / SR
    env = np.minimum(1.0, t / 0.008) * np.minimum(1.0, (dur - t) / 0.06)
    return (np.sin(2 * np.pi * 990.0 * t) * 0.32 + np.sin(2 * np.pi * 1980.0 * t) * 0.05) * env


def _heartbeat_pair(intensity=1.0):
    dur = 0.48
    n = int(dur * SR)
    t = np.arange(n) / SR
    lub = np.sin(2 * np.pi * 58 * t) * np.exp(-t * 34.0)
    t2 = np.maximum(0.0, t - 0.20)
    dub = np.where(t >= 0.20, np.sin(2 * np.pi * 52 * t2) * np.exp(-t2 * 38.0) * 0.75, 0.0)
    return np.tanh((lub + dub) * 2.0) * 0.9 * intensity


def _glitch(dur=0.45):
    n = int(dur * SR)
    t = np.arange(n) / SR
    noise = RNG.standard_normal(n)
    gate = (np.sin(2 * np.pi * (35 + 60 * np.random.rand()) * t) > np.random.uniform(-0.3, 0.5)).astype(float)
    sq = np.sign(np.sin(2 * np.pi * (180 + 240 * np.sin(2 * np.pi * 9 * t)) * t))
    sig = (noise * 0.55 * gate + sq * gate * 0.22)
    sig = np.round(sig * 5.0) / 5.0
    env = np.minimum(1.0, t / 0.004) * np.minimum(1.0, (dur - t) / 0.02)
    return highpass(sig * env, 450.0) * 0.55


def _footstep():
    n = int(0.16 * SR)
    t = np.arange(n) / SR
    thud = np.sin(2 * np.pi * (82 - 30 * t / 0.16) * t) * np.exp(-t * 38.0)
    grit = lowpass(RNG.standard_normal(n), 900.0) * np.exp(-t * 90.0) * 0.9
    return np.tanh((thud + grit) * 1.8) * 0.5


def _lightning_zap(dur=1.7):
    n = int(dur * SR)
    t = np.arange(n) / SR
    crackle = highpass(RNG.standard_normal(n), 1700.0) * np.exp(-t * 20.0) * (0.55 + 0.45 * np.sin(2 * np.pi * 43 * t) ** 2)
    f = 260.0 * np.exp(-t * 6.0) + 55.0
    ph = np.cumsum(2 * np.pi * f / SR)
    zap_tone = np.tanh(np.sin(ph) * 2.0) * np.exp(-t * 13.0) * 0.35
    rumble = lowpass(RNG.standard_normal(n), 190.0) * np.exp(-t * 2.1) * 1.5
    return np.tanh((crackle * 1.7 + zap_tone + rumble) * 1.3) * 0.85


def _portal_whoosh(dur=1.6):
    n = int(dur * SR)
    t = np.arange(n) / SR
    u = np.clip(t / max(dur, 1e-3), 0.0, 1.0)
    w = _whoosh(dur=dur)
    f = 220.0 * (3.2 ** u)
    ph = np.cumsum(2 * np.pi * f / SR)
    shimmer = (np.sin(ph) * 0.45 + np.sin(ph * 1.5) * 0.3 + np.sin(ph * 2.0) * 0.2)
    env = np.sin(np.pi * u) ** 1.4
    return np.tanh((w * 0.8 + shimmer * 0.45 * env) * 1.2) * 0.8


def _brass_bar(dur: float, freqs: tuple[float, ...]) -> np.ndarray:
    """Vectorized brass-like chord pad (detuned odd/even harmonics, lowpass filtered)."""
    n = max(64, int(dur * SR))
    t = np.arange(n) / SR
    l = np.zeros(n, dtype=np.float64)
    r = np.zeros(n, dtype=np.float64)
    for fi, f0 in enumerate(freqs):
        w1 = 2 * np.pi * (f0 * 0.9985) * t + fi * 0.7
        w2 = 2 * np.pi * (f0 * 1.0018) * t + fi * 1.3
        sig_l = (np.sin(w1) + 0.42 * np.sin(2 * w1) + 0.24 * np.sin(3 * w1) + 0.10 * np.sin(4 * w1))
        sig_r = (np.sin(w2) + 0.42 * np.sin(2 * w2) + 0.24 * np.sin(3 * w2) + 0.10 * np.sin(4 * w2))
        l += sig_l
        r += sig_r
    l = lowpass(l / max(1, len(freqs)), 1150.0)
    r = lowpass(r / max(1, len(freqs)), 1150.0)
    att = np.minimum(1.0, t / 0.35)
    rel = np.minimum(1.0, (dur - t) / 0.45)
    env = np.clip(att * rel, 0.0, 1.0)
    # Rhythmic 8th-note heroic pulse on top of sustained chord
    pulse = 0.78 + 0.22 * (0.5 + 0.5 * np.sin(2 * np.pi * 3.2 * t)) ** 2
    env = env * pulse
    return np.stack([l * env, r * env], axis=-1)


def process_voice(pcm: np.ndarray, kind: str = "narrator", sr: int = SR) -> np.ndarray:
    """Clean/polish narrator or transform into a demonic entity voice."""
    x = np.asarray(pcm, dtype=np.float64).copy()
    if len(x) < 64:
        return x
    if kind == "entity":
        # True time-stretch + pitch drop by 1.24x: output has 1.24x as many samples,
        # sampling input at i / 1.24 so nothing clamps into a DC tail.
        n_out = max(64, int(round(len(x) * 1.24)))
        idx = np.arange(n_out, dtype=np.float64) / 1.24
        xp = np.interp(idx, np.arange(len(x)), x)
        n = len(xp)
        # Subtle detuned octave/chorus double (kept to exact same length n)
        idx2 = np.clip(np.arange(n, dtype=np.float64) / 1.18, 0.0, len(x) - 1)
        x2 = np.interp(idx2, np.arange(len(x)), x)
        out = xp * 0.72 + x2 * 0.30
        out = lowpass(out, 3100.0)
        out = np.tanh(out * 2.2) * 0.75
        # Cavern echoes folded into a fixed-size buffer (no length drift)
        buf = out.copy()
        for delay_s, g in ((0.23, 0.40), (0.46, 0.24), (0.68, 0.13)):
            d = int(delay_s * sr)
            if d < n:
                buf[d:] += out[:-d] * g
        fade = min(int(0.08 * sr), n // 4)
        if fade > 0:
            buf[-fade:] *= np.linspace(1.0, 0.0, fade)
        peak = np.max(np.abs(buf)) + 1e-9
        return buf / peak * 0.92
    # Narrator: gentle high-pass (remove rumble), soft compression for intelligibility
    x = highpass(x, 85.0)
    x = np.tanh(x * 1.35) * 0.82
    return x


def build_mixture(
    dest: Path,
    duration: float,
    narration: list[dict],
    cuts: list[float] | None = None,
    moods_at: list[tuple[float, str]] | None = None,
    beat_events: list[dict] | None = None,
    rain_ranges: list[tuple[float, float]] | None = None,
    heart_ranges: list[tuple[float, float]] | None = None,
    step_ranges: list[tuple[float, float, float]] | None = None,
    target_mean_db: float = -16.5,
    target_peak: float = 0.86,
    theme: str = "horror",
) -> Path:
    """Render full stereo horror soundtrack and write WAV.

    narration: [{pcm: np.ndarray(float mono), start: float, kind: 'narrator'|'entity'}]
    moods_at: [(t_start, mood), ...] sorted by time (for drone tension shifts)
    beat_events: [{t: float, sfx: str, fx: list[str]}] - SFX triggers at specific beats
    """
    sr = SR
    n = max(int(duration * sr) + sr, sr)
    t = np.arange(n, dtype=np.float64) / sr

    music = np.zeros((n, 2), dtype=np.float64)
    sfx_bus = np.zeros((n, 2), dtype=np.float64)
    voice_bus = np.zeros((n, 2), dtype=np.float64)

    is_marvel = (theme == "marvel")
    if is_marvel:
        # 1) Heroic cinematic brass score in D minor (Dm -> Bb -> F -> C progression)
        chords = (
            (73.42, 110.0, 146.83, 174.61, 220.0),    # Dm
            (58.27, 116.54, 146.83, 174.61, 233.08),  # Bb
            (87.31, 130.81, 174.61, 220.0, 261.63),   # F
            (65.41, 130.81, 164.81, 196.0, 261.63),   # C
        )
        bar_len = 4.0
        nbars = int(duration / bar_len) + 2
        for bi in range(nbars):
            b0 = bi * bar_len
            b1 = min(duration + 0.5, b0 + bar_len + 0.35)
            if b0 >= duration:
                break
            seg = _brass_bar(b1 - b0, chords[bi % 4])
            _place(music, seg, b0, gain=0.52)
            # Soft timpani pulse on bar downbeat
            _place(sfx_bus, _boom(dur=0.85, base=68.0), b0, gain=0.22)
            # Soaring heroic melody brass note on 2nd half of each bar
            mel_freqs = (293.66, 349.23, 440.0, 392.0, 349.23, 293.66, 261.63, 293.66)
            mf = mel_freqs[bi % len(mel_freqs)]
            mel = _brass_bar(2.6, (mf, mf * 0.5))
            _place(music, mel, b0 + 1.6, gain=0.16)
        # Sub-bass fifth anchor under the brass bed
        sub = (0.6 * np.sin(2 * np.pi * 36.71 * t) + 0.4 * np.sin(2 * np.pi * 55.0 * t)) * 0.09
        music[:, 0] += sub
        music[:, 1] += sub
    else:
        # 1) Evolving dark drone bed (D minor / tritone cluster) + sub pulse
        f_env = 0.5 + 0.5 * np.sin(2 * np.pi * 0.11 * t)
        drone = (
            0.42 * np.sin(2 * np.pi * 36.71 * t + 0.6 * np.sin(2 * np.pi * 0.23 * t))
            + 0.30 * np.sin(2 * np.pi * 55.0 * t)
            + 0.20 * np.sin(2 * np.pi * 73.42 * t + 0.4 * np.sin(2 * np.pi * 0.31 * t))
            + 0.16 * np.sin(2 * np.pi * 77.78 * t)  # tritone tension (Eb vs D)
            + 0.11 * np.sin(2 * np.pi * 110.0 * t)
            + 0.08 * np.sin(2 * np.pi * 146.83 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.19 * t))
        ) * (0.65 + 0.35 * f_env)
        drone_l = drone + 0.05 * np.sin(2 * np.pi * 233.08 * t + np.sin(t))
        drone_r = drone + 0.05 * np.sin(2 * np.pi * 233.7 * t + np.cos(t))
        music[:, 0] = lowpass(drone_l, 520.0) * 0.28
        music[:, 1] = lowpass(drone_r, 520.0) * 0.28

    # High shimmer during climax / power moods (red for horror; ember/gold/cosmic for Marvel)
    if moods_at:
        red_mask = np.zeros(n)
        shimmer_moods = ("red", "ember", "gold", "cosmic") if is_marvel else ("red",)
        for idx, (mt, mood) in enumerate(moods_at):
            t_end = moods_at[idx + 1][0] if idx + 1 < len(moods_at) else duration
            if mood in shimmer_moods:
                a, b = int(mt * sr), min(n, int(t_end * sr))
                red_mask[a:b] = 1.0
        red_mask = lowpass(red_mask, 2.0)
        shimmer = (np.sin(2 * np.pi * 932.33 * t) * np.sin(2 * np.pi * 0.7 * t) * 0.5
                   + np.sin(2 * np.pi * 1244.5 * t) * 0.3) * (0.016 if is_marvel else 0.022)
        music[:, 0] += shimmer * red_mask * 0.8
        music[:, 1] += shimmer * red_mask * 1.1

    # Rain / wind ambience
    for (r0, r1) in (rain_ranges or []):
        a, b = max(0, int(r0 * sr)), min(n, int(r1 * sr))
        if b <= a:
            continue
        ln = b - a
        rn = RNG.standard_normal(ln)
        wind = lowpass(rn, 420.0) * 0.10 + highpass(rn, 1600.0) * 0.035
        env = np.minimum(1.0, np.arange(ln) / (0.5 * sr)) * np.minimum(1.0, (ln - np.arange(ln)) / (0.5 * sr))
        wst = wind * env
        music[a:b, 0] += wst * 0.9
        music[a:b, 1] += np.roll(wst, 211) * 0.9

    # Heartbeats in tension ranges
    hb = _heartbeat_pair()
    for (h0, h1) in (heart_ranges or []):
        cur = h0 + 0.2
        k = 0
        while cur < h1:
            interval = max(0.52, 0.88 - 0.25 * min(1.0, (cur - h0) / max(1.0, h1 - h0)))
            pan = 0.15 if k % 2 else -0.15
            _place(music, hb, cur, gain=0.55, pan=pan)
            cur += interval
            k += 1

    # Footsteps in movement ranges
    for (s0, s1, rate) in (step_ranges or []):
        step = _footstep()
        cur = s0 + 0.15
        k = 0
        while cur < s1:
            _place(sfx_bus, step, cur, gain=0.5 if rate < 4 else 0.75, pan=(-0.18 if k % 2 else 0.18))
            cur += 1.0 / max(1.0, rate)
            k += 1

    # Cut-synced sub-bass booms (keep quieter on adjacent micro-cuts within same cut group)
    last_boom = -10.0
    for ct in (cuts or []):
        if ct - last_boom < 0.22:
            continue
        gain = 0.62 if ct - last_boom < 1.1 else 0.88
        _place(sfx_bus, _boom(dur=1.35, base=84.0), ct, gain=gain)
        last_boom = ct

    # Beat-specific SFX
    used_sfx_times = {}
    for ev in (beat_events or []):
        et = float(ev.get("t", 0.0))
        fx = ev.get("fx") or []
        s = ev.get("sfx")
        if s == "boom":
            _place(sfx_bus, _boom(dur=1.7, base=68.0), et, gain=1.0)
        elif s == "stinger" or ("flash" in fx and not (is_marvel and ("lightning" in fx or s in ("lightning", "zap")))):
            if et - used_sfx_times.get("stinger", -99) > 0.35:
                _place(sfx_bus, _stinger(dur=1.6), et, gain=0.85)
                used_sfx_times["stinger"] = et
        elif s == "glitch" or "glitch" in fx:
            for k in range(3):
                gt = et + 0.06 + k * np.random.uniform(0.22, 0.55)
                _place(sfx_bus, _glitch(dur=float(np.random.uniform(0.12, 0.32))), gt,
                       gain=0.65, pan=float(np.random.uniform(-0.5, 0.5)))
        if s == "flatline":
            _place(sfx_bus, _flatline(dur=1.45), et + 0.12, gain=0.8)
        elif s == "whoosh":
            _place(sfx_bus, _whoosh(dur=0.7), max(0.0, et - 0.15), gain=0.8, pan=-0.4)
            _place(sfx_bus, _whoosh(dur=0.8), max(0.0, et + 0.55), gain=0.7, pan=0.45)
        elif s == "riser":
            _place(sfx_bus, _riser(dur=1.8), max(0.0, et - 1.4), gain=0.75)
        elif s == "door":
            _place(sfx_bus, _boom(dur=1.2, base=110.0), et, gain=0.65)
            _place(sfx_bus, _glitch(dur=0.35), et + 0.18, gain=0.25)
        elif s in ("lightning", "zap") or ("lightning" in fx and et - used_sfx_times.get("zap", -99) > 1.0):
            if et - used_sfx_times.get("zap", -99) > 0.8:
                _place(sfx_bus, _lightning_zap(dur=1.7), et, gain=0.95)
                _place(sfx_bus, _boom(dur=1.4, base=62.0), et + 0.05, gain=0.75)
                used_sfx_times["zap"] = et
        elif s == "portal":
            _place(sfx_bus, _portal_whoosh(dur=1.7), max(0.0, et - 0.25), gain=0.85)
        elif s == "impact":
            _place(sfx_bus, _boom(dur=1.5, base=72.0), et, gain=0.95)
        elif s == "magic":
            _place(sfx_bus, _portal_whoosh(dur=1.3), et, gain=0.65)

    # Extra riser before final climax (last 1.8s before last red/ember mood block)
    if moods_at:
        climax_moods = ("red", "ember") if is_marvel else ("red",)
        red_starts = [mt for (mt, m) in moods_at if m in climax_moods]
        if red_starts:
            last_red = red_starts[-1]
            if last_red > 3.0:
                _place(sfx_bus, _riser(dur=1.85), max(0.0, last_red - 1.85), gain=0.65)

    # 2) Narration placement + ducking mask
    speech_mask = np.zeros(n)
    for item in narration:
        pcm = item.get("pcm")
        if pcm is None or len(pcm) == 0:
            continue
        kind = item.get("kind", "narrator")
        start = float(item["start"])
        if kind == "entity":
            # entity voice sits slightly behind/around narrator (wide stereo + darker)
            proc = process_voice(pcm, "entity", sr)
            _place(voice_bus, proc, start, gain=1.15, pan=0.18)
            _place(voice_bus, proc, start + 0.028, gain=0.55, pan=-0.35)
        else:
            proc = process_voice(pcm, "narrator", sr)
            _place(voice_bus, proc, start, gain=1.0, pan=0.0)
        a = max(0, int((start - 0.18) * sr))
        b = min(n, int((start + len(proc) / sr + (0.85 if kind == "entity" else 0.25)) * sr))
        if b > a:
            speech_mask[a:b] = 1.0
    # Smooth duck envelope (~80 ms attack/release via 6 Hz lowpass on binary mask)
    duck_raw = lowpass(speech_mask, 6.0)
    duck = 1.0 - 0.68 * np.clip(duck_raw, 0.0, 1.0)

    music *= duck[:, None]
    # Footsteps/light SFX duck slightly, big booms punch through
    sfx_bus *= (0.55 + 0.45 * duck[:, None])

    mix = music + sfx_bus + voice_bus
    # Trim trailing silence to requested duration
    n_out = int(duration * sr)
    mix = mix[:n_out]

    # Master loudness match: soft-knee limiter + gain iterations toward reference RMS/peak
    target_rms = 10 ** (target_mean_db / 20.0)
    gain = 1.0
    knee = 0.48
    ceiling = 0.88
    out = mix
    for _ in range(5):
        scaled = mix * gain
        a = np.abs(scaled)
        shaped = np.where(a <= knee, scaled,
                          np.sign(scaled) * (knee + (ceiling - knee) * np.tanh((a - knee) / (ceiling - knee))))
        rms = float(np.sqrt(np.mean(shaped ** 2))) + 1e-12
        pk = float(np.max(np.abs(shaped))) + 1e-12
        # Adjust gain to push RMS toward target without exceeding peak ceiling
        need = target_rms / rms
        peak_cap = target_peak / pk
        factor = min(need, peak_cap * 1.05)
        factor = max(0.8, min(1.6, factor))
        gain *= factor
    a = np.abs(mix * gain)
    out = np.where(a <= knee, mix * gain,
                   np.sign(mix * gain) * (knee + (target_peak - knee) * np.tanh((a - knee) / (target_peak - knee))))
    out = np.clip(out, -0.99, 0.99)
    out[-int(0.08 * sr):] *= np.linspace(1.0, 0.0, int(0.08 * sr))[:, None]

    pcm16 = (out * 32767.0).astype(np.int16)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    rms_db = 20 * np.log10(np.sqrt(np.mean(out ** 2)) + 1e-12)
    pk_db = 20 * np.log10(np.max(np.abs(out)) + 1e-12)
    print(f"[cine_audio] mix written: {duration:.2f}s mean={rms_db:.1f} dBFS peak={pk_db:.1f} dBFS -> {dest}", flush=True)
    return dest
