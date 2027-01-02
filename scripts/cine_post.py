"""Hybrid post-production pipeline (numpy + Pillow only; streams raw RGB to ffmpeg).

Takes rendered 3D frames (frames3d/f_XXXXX.png), interpolates/blends them to output
fps, applies cinematic color LUT, bloom, chromatic aberration, vignette, grain,
particles, speed lines, impact flashes & glitch slices, then draws crisp full-res
typography (3-line tilted hook stack, PLAYER/STATUS HUD, server clock, kinetic
subtitles, watermark, TO BE CONTINUED) and pipes into ffmpeg with mix.wav.
"""
from __future__ import annotations

import math
import os
import random
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent

# Grade recipe per mood: (gamma, contrast, (r_mul, g_mul, b_mul), (r_lift, g_lift, b_lift), saturation)
GRADES = {
    "cold": (1.05, 1.20, (0.96, 1.00, 1.09), (0.008, 0.014, 0.028), 1.22),
    "blue": (1.06, 1.22, (0.90, 0.97, 1.14), (0.006, 0.012, 0.034), 1.26),
    "red": (0.98, 1.24, (1.14, 0.90, 0.88), (0.026, 0.0, 0.002), 1.48),
    "sodium": (1.02, 1.18, (1.08, 1.00, 0.90), (0.018, 0.010, 0.008), 1.28),
    "green": (1.04, 1.20, (0.88, 1.10, 0.92), (0.004, 0.020, 0.008), 1.28),
    "sick": (1.04, 1.18, (0.94, 1.08, 0.86), (0.012, 0.020, 0.004), 1.24),
    "mono": (1.12, 1.30, (1.0, 1.0, 1.03), (0.012, 0.012, 0.014), 0.16),
    # ---- Marvel-universe cinematic grades ----
    "gold": (1.02, 1.16, (1.08, 1.00, 0.88), (0.014, 0.010, 0.004), 1.26),
    "cosmic": (1.03, 1.18, (1.00, 0.95, 1.12), (0.010, 0.008, 0.026), 1.32),
    "arc": (1.03, 1.18, (0.93, 1.02, 1.10), (0.006, 0.016, 0.028), 1.28),
    "mystic": (1.02, 1.16, (1.08, 1.00, 0.90), (0.016, 0.010, 0.006), 1.28),
    "ember": (0.99, 1.20, (1.12, 0.96, 0.88), (0.020, 0.006, 0.004), 1.34),
    "storm": (1.02, 1.20, (0.95, 1.01, 1.12), (0.010, 0.016, 0.030), 1.26),
}


def _build_lut(gamma, contrast, mul, lift):
    x = np.linspace(0.0, 1.0, 256, dtype=np.float32)
    x = np.clip(x, 0.0, 1.0) ** gamma
    x = (x - 0.45) * contrast + 0.45
    lut = np.zeros((3, 256), dtype=np.float32)
    for c in range(3):
        v = x * mul[c] + lift[c]
        lut[c] = np.clip(v, 0.0, 1.0)
    return lut


_LUT_CACHE = {m: _build_lut(*g[:4]) for m, g in GRADES.items()}
_LUT_U8 = {m: np.clip(np.rint(l * 255.0), 0, 255).astype(np.uint8) for m, l in _LUT_CACHE.items()}


def font_path(kind: str) -> str | None:
    if kind == "impact":
        cands = [
            r"C:\Windows\Fonts\impact.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            str(ROOT / "vendor" / "LilitaOne.woff2"),
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
    elif kind == "chunky":
        cands = [
            str(ROOT / "vendor" / "LilitaOne.woff2"),
            r"C:\Windows\Fonts\impact.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    elif kind == "mono":
        cands = [
            r"C:\Windows\Fonts\consolab.ttf",
            r"C:\Windows\Fonts\consola.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    else:
        cands = [
            r"C:\Windows\Fonts\consola.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


_FONTS = {}


def get_font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    size = max(8, int(size))
    key = (kind, size)
    if key not in _FONTS:
        p = font_path(kind)
        if p:
            _FONTS[key] = ImageFont.truetype(p, size)
        else:
            _FONTS[key] = ImageFont.load_default(size=size)
    return _FONTS[key]


def text_wh(draw, text, font, sw=0):
    b = draw.textbbox((0, 0), text, font=font, stroke_width=sw)
    return b[2] - b[0], b[3] - b[1]


KEYWORDS_RED = {
    "dead", "die", "died", "never", "blood", "kill", "killed", "killer", "banned", "terminated",
    "death", "corpse", "scream", "screaming", "no", "not", "don't", "never.", "dead.", "dead,",
}
KEYWORDS_YEL = {
    "midnight", "run", "behind", "now", "3", "door", "zero", "3am", "03:00", "one", "only",
    "tonight", "look", "blink", "name", "usernames", "username", "alone", "stop", "out", "here",
}
KEYWORDS_MARVEL_GOLD = {
    "thor", "doom", "tony", "stark", "iron", "ironman", "marvel", "avengers", "avenger", "mask",
    "shield", "hammer", "mjolnir", "vibranium", "titan", "thanos", "strange", "spider", "spiderman",
    "wakanda", "616", "loki", "captain", "america", "banner", "hulk", "wanda", "vision", "ultron",
    "galactus", "tva", "sanctum", "doomsday", "infinity", "gauntlet", "suit", "armor",
}
KEYWORDS_MARVEL_CYAN = {
    "secret", "truth", "reveal", "inside", "behind", "never", "hidden", "real", "face", "power",
    "time", "world", "snap", "raaz", "sach", "asli", "kyun", "andar", "chehra", "asli", "pehli",
    "aakhiri", "chhupa", "chhipa", "haqeeqat", "bhool", "bacha", "bacha",
}


class PostRenderer:
    def __init__(self, frames_dir: Path, out_w: int, out_h: int, fps: int = 24,
                 fps_3d: int = 12, watermark: str = "VIRALFORGE", quality: str = "high",
                 theme: str = "horror", strict: bool = True):
        self.frames_dir = Path(frames_dir)
        self.W, self.H = out_w, out_h
        self.fps = fps
        self.fps_3d = fps_3d
        self.watermark = watermark or "VIRALFORGE"
        self.quality = quality
        self.theme = theme or "horror"
        self.strict = bool(strict)
        self.is_marvel = self.theme == "marvel"
        self.max_frame_idx: int | None = None
        # Process heavy pixel FX at half-res then upscale cleanly for sharp text
        self.pw = max(64, out_w // 2)
        self.ph = max(64, out_h // 2)
        self.portrait = out_h > out_w

        yy, xx = np.mgrid[0:self.ph, 0:self.pw].astype(np.float32)
        nx = (xx / self.pw - 0.5) * 2.0
        ny = (yy / self.ph - 0.5) * 2.0
        r2 = nx * nx * 0.85 + ny * ny
        self.vign = (1.0 - 0.46 * np.clip(r2 / 1.65, 0, 1.4) ** 1.35).astype(np.float32)[..., None]
        rng = np.random.default_rng(777)
        self.grain_bank = [
            rng.normal(0.0, 1.0, (self.ph, self.pw)).astype(np.float32) for _ in range(12)
        ]
        self.rng = random.Random(4242)

        # Static particle seeds
        self.dust_seeds = [(self.rng.random(), self.rng.random(), self.rng.uniform(0.004, 0.02),
                            self.rng.uniform(-0.012, 0.012), self.rng.uniform(1.2, 3.4), self.rng.uniform(0, 6.28))
                           for _ in range(42)]
        self.rain_seeds = [(self.rng.random(), self.rng.random(), self.rng.uniform(1.4, 2.6))
                           for _ in range(95)]
        self.ember_seeds = [(self.rng.random(), self.rng.random(), self.rng.uniform(0.08, 0.26),
                             self.rng.uniform(1.5, 4.0), self.rng.uniform(0, 6.28)) for _ in range(58)]
        self.speed_seeds = [(self.rng.uniform(0, 6.283), self.rng.uniform(0.32, 0.62), self.rng.uniform(0.08, 0.45))
                            for _ in range(70)]
        # Precompute vignette mask as PIL L image for fast composition if needed
        self._img_cache_idx = -1
        self._img_cache = None

    # ---------------- 3D frame loading & interpolation ----------------

    def load_3d(self, idx: int) -> Image.Image:
        if self.strict and self.max_frame_idx is not None and idx > self.max_frame_idx:
            idx = self.max_frame_idx
        if idx == self._img_cache_idx and self._img_cache is not None:
            return self._img_cache
        p = self.frames_dir / f"f_{idx:05d}.png"
        if self.strict:
            if idx < 0 or not p.exists() or p.stat().st_size < 1024:
                raise RuntimeError(
                    f"Missing or incomplete Blender 3D frame {p} (idx={idx}). "
                    "Strict 3D mode forbids nearest-frame fill or placeholder frames."
                )
            try:
                im = Image.open(p).convert("RGB")
            except Exception as exc:
                raise RuntimeError(f"Corrupt Blender 3D frame {p}: {exc}") from exc
            if im.size != (self.pw, self.ph):
                im = im.resize((self.pw, self.ph), Image.BILINEAR)
            self._img_cache_idx = idx
            self._img_cache = im
            return im
        if not p.exists():
            import bisect
            avail = sorted(int(q.stem.split("_")[1]) for q in self.frames_dir.glob("f_*.png")
                           if q.stem.split("_")[1].isdigit())
            if avail:
                pos = bisect.bisect_left(avail, idx)
                cands = []
                if pos < len(avail):
                    cands.append(avail[pos])
                if pos > 0:
                    cands.append(avail[pos - 1])
                best = min(cands, key=lambda c: abs(c - idx))
                p = self.frames_dir / f"f_{best:05d}.png"
        if p.exists():
            im = Image.open(p).convert("RGB")
        else:
            im = Image.new("RGB", (self.pw, self.ph), (8, 10, 18))
        if im.size != (self.pw, self.ph):
            im = im.resize((self.pw, self.ph), Image.BILINEAR)
        self._img_cache_idx = idx
        self._img_cache = im
        return im

    def base_3d_frame(self, t: float, time_map: list[tuple[float, float, float, float]]) -> tuple[Image.Image, float, float]:
        """Map output time t -> continuous 3D frame position, return (blended PIL image, local u, shot_age)."""
        # time_map entries: (t_out0, t_out1, f3d0, f3d1)
        seg = None
        for s in time_map:
            if s[0] <= t < s[1]:
                seg = s
                break
        if seg is None:
            seg = time_map[-1] if t >= time_map[-1][1] else time_map[0]
        t0, t1, f0, f1 = seg
        u = max(0.0, min(1.0, (t - t0) / max(1e-4, t1 - t0)))
        pos = f0 + (f1 - f0) * u
        i0 = int(math.floor(pos))
        frac = pos - i0
        if frac < 0.02:
            im = self.load_3d(i0)
            return im.copy(), u, t - t0
        a = np.asarray(self.load_3d(i0), dtype=np.float32)
        b = np.asarray(self.load_3d(i0 + 1), dtype=np.float32)
        mix = a + (b - a) * frac
        return Image.fromarray(np.clip(mix, 0, 255).astype(np.uint8)), u, t - t0

    # ---------------- pixel FX ----------------

    def apply_grade_fx(self, im: Image.Image, mood: str, t: float, f: int,
                       fx: set[str], fx_strength: float, flash_amt: float) -> Image.Image:
        arr_u8 = np.asarray(im, dtype=np.uint8)
        lut_u8 = _LUT_U8.get(mood, _LUT_U8["cold"])
        sat = GRADES.get(mood, GRADES["cold"])[4]

        # Fast direct 8-bit LUT lookup per channel, then float for sat/bloom/grain
        mapped = np.empty_like(arr_u8)
        for c in range(3):
            mapped[..., c] = lut_u8[c][arr_u8[..., c]]
        out = mapped.astype(np.float32) * (1.0 / 255.0)

        # Saturation
        lum = (out[..., 0] * 0.2126 + out[..., 1] * 0.7152 + out[..., 2] * 0.0722)[..., None]
        out = np.clip(lum + (out - lum) * sat, 0.0, 1.0)

        # Bloom (fast small-res bright pass)
        mx = out.max(axis=2)
        bright_mask = np.clip((mx - 0.66) / 0.34, 0.0, 1.0)[..., None]
        bright = out * bright_mask
        bimg = Image.fromarray((bright * 255).astype(np.uint8)).resize((self.pw // 5, self.ph // 5), Image.BILINEAR)
        bimg = bimg.filter(ImageFilter.GaussianBlur(radius=5))
        bimg = bimg.resize((self.pw, self.ph), Image.BILINEAR)
        bloom = np.asarray(bimg, dtype=np.float32) * (1.0 / 255.0)
        b_strength = 0.62 if mood == "red" else 0.48
        out = 1.0 - (1.0 - out) * (1.0 - np.clip(bloom * b_strength * 1.4, 0, 0.9))
        if "glow_pulse" in fx:
            # Deterministic power surge bloom (pure function of t -> shard-safe)
            pulse = 0.5 + 0.5 * math.sin(t * 9.5)
            out = 1.0 - (1.0 - out) * (1.0 - np.clip(bloom * (0.55 + 0.85 * pulse), 0, 0.9))

        # Vignette & grain
        out *= self.vign
        out += self.grain_bank[f % len(self.grain_bank)][..., None] * (0.020 + 0.016 * fx_strength)
        out = np.clip(out, 0.0, 1.0)

        # Glitch slice displacement
        if "glitch" in fx and self.rng.random() < 0.55:
            arr8 = (out * 255).astype(np.uint8)
            for _ in range(self.rng.randint(4, 11)):
                y0 = self.rng.randint(0, max(1, self.ph - 20))
                hh = self.rng.randint(5, max(8, self.ph // 22))
                shift = self.rng.randint(-self.pw // 7, self.pw // 7)
                band = arr8[y0:min(self.ph, y0 + hh)]
                arr8[y0:min(self.ph, y0 + hh)] = np.roll(band, shift, axis=1)
            out = arr8.astype(np.float32) * (1.0 / 255.0)

        arr8 = np.clip(out * 255.0, 0, 255).astype(np.uint8)

        # Chromatic aberration (horizontal R/B channel offset)
        ca = 1 + int(2 * fx_strength) + (6 if ("glitch" in fx and self.rng.random() < 0.35) else 0)
        if ca > 0 and self.pw > 2 * ca + 4:
            r = arr8[:, :, 0].copy()
            b = arr8[:, :, 2].copy()
            r[:, ca:] = arr8[:, :-ca, 0]
            b[:, :-ca] = arr8[:, ca:, 2]
            arr8[:, :, 0] = r
            arr8[:, :, 2] = b

        # Impact flash / negative frame
        if flash_amt > 0.01:
            if flash_amt > 0.82 and f % 2 == 1:
                arr8 = (255 - arr8).astype(np.uint8)
            arr8 = (arr8.astype(np.float32) * (1 - 0.55 * flash_amt) + 255 * 0.55 * flash_amt).astype(np.uint8)

        im2 = Image.fromarray(arr8).resize((self.W, self.H), Image.BICUBIC)
        if self.quality != "fast":
            im2 = im2.filter(ImageFilter.UnsharpMask(radius=1.3, percent=80, threshold=3))
        if "hud_glow" in fx:
            # Glowing cyan HUD corner brackets + subtle scan sweep (deterministic in t)
            d = ImageDraw.Draw(im2, "RGBA")
            W, H = self.W, self.H
            m = int(W * 0.045)
            ln = int(W * 0.085)
            lw = max(2, W // 260)
            pulse = 0.65 + 0.35 * math.sin(t * 5.0)
            col = (80, 230, 255, int(210 * pulse))
            for cx, cy, dxs, dys in ((m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)):
                d.line([(cx, cy), (cx + dxs * ln, cy)], fill=col, width=lw)
                d.line([(cx, cy), (cx, cy + dys * ln)], fill=col, width=lw)
                d.ellipse([cx - lw, cy - lw, cx + lw, cy + lw], fill=(210, 250, 255, int(230 * pulse)))
            sy = int((t * 0.55 % 1.0) * H)
            d.line([(m, sy), (W - m, sy)], fill=(90, 230, 255, 46), width=max(1, lw // 2))
        return im2

    # ---------------- particles & camera shake ----------------

    def draw_particles(self, im: Image.Image, t: float, f: int, fx: set[str]):
        d = ImageDraw.Draw(im, "RGBA")
        W, H = self.W, self.H
        if "rain" in fx:
            for (rx, ry, spd) in self.rain_seeds:
                x = ((rx * W - t * spd * 0.18 * H) % (W + 80)) - 40
                y = ((ry * H + t * spd * 1.9 * H) % (H + 80)) - 40
                ln = H * 0.045 * spd * 0.6
                d.line([(x, y), (x - ln * 0.18, y + ln)], fill=(165, 195, 240, 62), width=2 if self.W > 1200 else 1)
        if "embers" in fx or "embers_bg" in fx:
            for (ex, ey, spd, sz, ph) in self.ember_seeds:
                y = (ey - t * spd) % 1.0
                x = (ex + 0.03 * math.sin(t * 1.8 + ph)) % 1.0
                px, py = x * W, (1.0 - y) * H
                r = sz * (W / 900.0) * (0.8 + 0.4 * math.sin(t * 9 + ph))
                a = int(190 * (0.5 + 0.5 * math.sin(t * 6 + ph)))
                d.ellipse([px - r, py - r, px + r, py + r], fill=(255, int(90 + 70 * math.sin(ph)), 20, a))
        if "dust" in fx or ("embers" not in fx and "rain" not in fx):
            for (dx, dy, spd, vx, sz, ph) in self.dust_seeds:
                x = (dx + vx * t) % 1.0
                y = (dy - spd * t * 0.6) % 1.0
                a = int(50 + 45 * math.sin(t * 2 + ph))
                r = sz * (W / 900.0)
                d.ellipse([x * W - r, y * H - r, x * W + r, y * H + r], fill=(210, 225, 255, max(15, a)))

        if "speedlines" in fx:
            cx, cy = W * 0.5, H * 0.46
            maxr = math.hypot(W, H) * 0.55
            for (ang, r0f, rf) in self.speed_seeds:
                a0 = ang + t * 0.35
                r0 = maxr * (r0f + 0.05 * math.sin(t * 20 + ang * 7))
                r1 = r0 + maxr * rf
                d.line([(cx + math.cos(a0) * r0, cy + math.sin(a0) * r0),
                        (cx + math.cos(a0) * r1, cy + math.sin(a0) * r1)],
                       fill=(225, 235, 255, 70), width=max(2, W // 480))

    def apply_shake(self, im: Image.Image, amp_px: float, f: int) -> Image.Image:
        if amp_px < 0.8:
            return im
        dx = int(round(amp_px * math.sin(f * 2.7 + 0.3) + amp_px * 0.5 * math.sin(f * 7.3)))
        dy = int(round(amp_px * math.cos(f * 3.1) + amp_px * 0.4 * math.cos(f * 9.1)))
        if dx == 0 and dy == 0:
            return im
        W, H = self.W, self.H
        out = Image.new("RGB", (W, H), (0, 0, 0))
        sx0, sx1 = max(0, -dx), min(W, W - dx)
        sy0, sy1 = max(0, -dy), min(H, H - dy)
        if sx1 > sx0 and sy1 > sy0:
            out.paste(im.crop((sx0, sy0, sx1, sy1)), (sx0 + dx, sy0 + dy))
        return out

    # ---------------- typography overlays ----------------

    def draw_hook_stack(self, im: Image.Image, hook: list[str], t: float, dur: float):
        if t < 0 or t >= dur or not hook:
            return
        W, H = self.W, self.H
        lines = [ln.upper() for ln in hook[:3]]
        base_sz = int((W * 0.125) if self.portrait else (W * 0.058))
        font = get_font("impact", base_sz)
        dtmp = ImageDraw.Draw(Image.new("RGB", (4, 4)))
        sw = max(4, base_sz // 11)
        max_w = max(text_wh(dtmp, ln, font, sw)[0] for ln in lines)
        tw, th = max_w + base_sz, int(base_sz * 1.18 * len(lines)) + base_sz
        tile = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        td = ImageDraw.Draw(tile)
        y = base_sz * 0.45
        glow_fill = (232, 158, 24, 215) if self.is_marvel else (205, 12, 18, 210)
        glow_strk = (150, 92, 8, 200) if self.is_marvel else (150, 5, 10, 200)
        for i, ln in enumerate(lines):
            lw, lh = text_wh(td, ln, font, sw)
            x = (tw - lw) // 2
            # Outer glow shadow + crisp black stroke + white fill
            for ox, oy in ((3, 5), (-2, 4), (4, -2)):
                td.text((x + ox, y + oy), ln, font=font, fill=glow_fill,
                        stroke_width=sw, stroke_fill=glow_strk)
            td.text((x, y), ln, font=font, fill=(248, 248, 250, 255),
                    stroke_width=sw, stroke_fill=(8, 8, 12, 255))
            y += base_sz * 1.13

        rot = tile.rotate(-4.0, resample=Image.BICUBIC, expand=True)
        # Pop-in scale over first 0.2s + tiny punchy tremor
        if t < 0.22:
            k = t / 0.22
            sc = 1.38 - 0.38 * (1 - (1 - k) ** 3)
        else:
            sc = 1.0 + 0.012 * math.sin(t * 26.0)
        nw, nh = max(1, int(rot.width * sc)), max(1, int(rot.height * sc))
        if (nw, nh) != rot.size:
            rot = rot.resize((nw, nh), Image.BICUBIC)
        fade = 1.0
        if t > dur - 0.16:
            fade = max(0.0, (dur - t) / 0.16)
        if fade < 0.999:
            alpha = rot.getchannel("A").point(lambda v: int(v * fade))
            rot.putalpha(alpha)

        cx = int(W * (0.53 if self.portrait else 0.72))
        cy = int(H * (0.235 if self.portrait else 0.45))
        im.paste(rot, (cx - nw // 2, cy - nh // 2), rot)

    def draw_clock_hud(self, im: Image.Image, clock_pair: tuple[str, str], t: float, dur_total: float,
                       sub: str | None = None):
        W, H = self.W, self.H
        c0, c1 = clock_pair
        # Switch to climax time in the back half, flicker around transition
        sw_t = dur_total * 0.42
        label = c1 if t >= sw_t else c0
        if abs(t - sw_t) < 0.45 and int(t * 24) % 3 == 0:
            label = c0 if t < sw_t else c0
        d = ImageDraw.Draw(im, "RGBA")
        fsm = get_font("mono", int(W * (0.019 if self.portrait else 0.0115)))
        fbig = get_font("mono", int(W * (0.036 if self.portrait else 0.021)))
        pad = int(W * 0.013)
        lbl_txt = "EARTH-616 TIME" if self.is_marvel else "SERVER  TIME"
        tw = text_wh(d, label, fbig)[0]
        lw, _ = text_wh(d, lbl_txt, fsm)
        bw = max(tw, lw) + pad * 2
        head_h = int(fsm.size * 1.35)
        bh = head_h + int(fbig.size * 1.35) + pad * 2
        x1 = W - int(W * 0.028)
        y0 = int(H * (0.072 if self.portrait else 0.06))
        x0 = x1 - bw
        box_out = (230, 175, 45, 150) if self.is_marvel else (90, 160, 220, 110)
        lbl_col = (255, 210, 95, 235) if self.is_marvel else (150, 200, 240, 235)
        d.rounded_rectangle([x0, y0, x1, y0 + bh], radius=10, fill=(6, 10, 16, 195),
                            outline=box_out, width=2)
        d.text((x0 + pad, y0 + pad // 2), lbl_txt, font=fsm, fill=lbl_col)
        if self.is_marvel:
            col = (255, 202, 52, 255) if t >= sw_t else (120, 235, 255, 255)
            sub_col = (255, 202, 52, 235)
        else:
            col = (255, 80, 80, 255) if t >= sw_t else (150, 235, 255, 255)
            sub_col = (255, 80, 80, 235)
        d.text((x0 + pad, y0 + pad // 2 + head_h), label, font=fbig, fill=col,
               stroke_width=2, stroke_fill=(0, 0, 0, 230))
        if sub:
            d.text((x0 + pad, y0 + bh + int(fsm.size * 0.35)), sub, font=fsm, fill=sub_col,
                   stroke_width=2, stroke_fill=(0, 0, 0, 210))

    def draw_watermark(self, im: Image.Image):
        W, H = self.W, self.H
        d = ImageDraw.Draw(im, "RGBA")
        f = get_font("mono", int(W * (0.021 if self.portrait else 0.013)))
        x, y = int(W * 0.028), int(H * (0.028 if self.portrait else 0.03))
        d.text((x + 2, y + 2), self.watermark, font=f, fill=(0, 0, 0, 140))
        d.text((x, y), self.watermark, font=f, fill=(235, 240, 250, 155))

    def draw_hud_panel(self, im: Image.Image, players: list[str], status: str, u: float, t: float):
        W, H = self.W, self.H
        d = ImageDraw.Draw(im, "RGBA")
        rows = (players or ["V0idWalker", "Kx1_99", "Milo_Blox", "N0va_0112", "AshGaming7"])[:5]
        fs = int(W * (0.029 if self.portrait else 0.0175))
        f_row = get_font("mono", fs)
        f_head = get_font("mono", int(fs * 0.72))
        f_st = get_font("mono", int(fs * 1.62))
        pad = int(fs * 0.95)
        row_h = int(fs * 1.58)
        prefix = "FILE:  " if self.is_marvel else "PLAYER:  "
        labels = [f"{prefix}{p}" for p in rows]
        st_txt = (status or ("STATUS: CLASSIFIED" if self.is_marvel else "STATUS: DEAD")).upper()
        tmp = ImageDraw.Draw(Image.new("RGB", (4, 4)))
        tag_on, tag_off = ("ACTIVE", "LOST") if self.is_marvel else ("ALIVE", "DEAD")
        tag_w = max(tmp.textlength(tag_on, font=f_row), tmp.textlength(tag_off, font=f_row))
        max_row = max(tmp.textlength(s, font=f_row) + tag_w + 28 for s in labels)
        max_w = max(max_row, tmp.textlength(st_txt, font=f_st) + 8)
        bw = min(int(W * 0.94), max_w + pad * 2)
        bh = row_h * (len(labels) + 1) + pad * 2 + int(fs * 1.1)
        cx = int(W * 0.5)
        y0 = int(H * (0.315 if self.portrait else 0.25))
        x0 = cx - bw // 2
        x1, y1 = x0 + bw, y0 + bh

        # Glitch jitter of whole panel on glitch flicker frames
        jx = int(random.Random(int(t * 30)).uniform(-7, 7)) if (u > 0.55 and int(t * 20) % 5 == 0) else 0
        x0 += jx
        x1 += jx

        panel_out = (235, 175, 45, 185) if self.is_marvel else (220, 30, 40, 170)
        head_bg = (26, 20, 6, 215) if self.is_marvel else (22, 8, 14, 215)
        head_txt_col = (255, 212, 100, 240) if self.is_marvel else (190, 210, 235, 240)
        head_title = "MARVEL DATABASE" if self.is_marvel else "SERVER PLAYERS"
        head_right = f"{len(rows)} FILES" if self.is_marvel else f"{len(rows)} ONLINE"
        d.rounded_rectangle([x0, y0, x1, y1], radius=14, fill=(5, 8, 14, 188),
                            outline=panel_out, width=3)
        d.rectangle([x0, y0, x1, y0 + int(fs * 1.35)], fill=head_bg)
        d.text((x0 + pad, y0 + int(fs * 0.22)), head_title, font=f_head, fill=head_txt_col)
        d.text((x1 - pad - text_wh(d, head_right, f_head)[0], y0 + int(fs * 0.22)),
               head_right, font=f_head, fill=(130, 230, 160, 230))

        dead_cut = 5 - int(min(4, max(0, (u - 0.18) * 7))) if u > 0.18 else 5
        for i, s in enumerate(labels):
            ry = y0 + int(fs * 1.45) + pad // 3 + i * row_h
            col = (235, 238, 245, 245) if i < dead_cut else (175, 175, 185, 215)
            d.text((x0 + pad, ry), s, font=f_row, fill=col, stroke_width=1, stroke_fill=(0, 0, 0, 200))
            tag = tag_on if i < dead_cut else tag_off
            if self.is_marvel:
                tcol = (90, 230, 255, 235) if i < dead_cut else (255, 190, 60, 245)
            else:
                tcol = (90, 235, 120, 235) if i < dead_cut else (255, 50, 50, 245)
            tw_ = d.textlength(tag, font=f_row)
            d.text((x1 - pad - tw_, ry), tag, font=f_row, fill=tcol)

        # Big status line centered with soft bloom + crisp black-stroked text
        sy = y0 + int(fs * 1.45) + pad // 3 + len(labels) * row_h + int(fs * 0.22)
        flicker = 1.0 if (int(t * 24) % 7 != 0) else 0.4
        scol = ((int(255 * flicker), int(202 * flicker), int(48 * flicker), 255) if self.is_marvel
                else (int(255 * flicker), int(42 * flicker), int(42 * flicker), 255))
        st_w = d.textlength(st_txt, font=f_st)
        sx = int(x0 + (bw - st_w) / 2)
        glow_layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow_layer)
        gd.text((sx, sy), st_txt, font=f_st,
                fill=((255, 175, 20, 165) if self.is_marvel else (255, 10, 10, 170)))
        glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=max(2.0, fs * 0.16)))
        im_rgba = im.convert("RGBA")
        im_rgba.alpha_composite(glow_layer)
        im.paste(im_rgba.convert("RGB"))
        d = ImageDraw.Draw(im, "RGBA")
        d.text((sx, sy), st_txt, font=f_st, fill=scol, stroke_width=2, stroke_fill=(0, 0, 0, 255))

    def draw_captions(self, im: Image.Image, chunks: list[dict], t: float):
        # chunks: [{words: [(word, t0, t1)], t0, t1, text}]
        active = None
        for ch in chunks:
            if ch["t0"] <= t < ch["t1"]:
                active = ch
                break
        if active is None:
            return
        W, H = self.W, self.H
        d = ImageDraw.Draw(im, "RGBA")
        txt = active["text"].upper()
        size = int(W * (0.062 if self.portrait else 0.038))
        font = get_font("chunky", size)
        sw = max(3, size // 11)
        tw, th = text_wh(d, txt, font, sw)
        maxw = W * 0.88
        if tw > maxw:
            size = max(20, int(size * maxw / tw))
            font = get_font("chunky", size)
            sw = max(3, size // 11)
            tw, th = text_wh(d, txt, font, sw)

        # Pop-in on new chunk (scale font cleanly so spacing stays exact)
        age = t - active["t0"]
        pop = 1.12 if age < 0.07 else (1.05 if age < 0.13 else 1.0)
        if pop != 1.0:
            size = int(size * pop)
            font = get_font("chunky", size)
            sw = max(3, size // 11)
            tw, th = text_wh(d, txt, font, sw)
        y_base = int(H * (0.805 if self.portrait else 0.865))

        words = txt.split()
        space_w = max(d.textlength(" ", font=font) * 1.4, size * 0.34)
        total_w = sum(d.textlength(w, font=font) for w in words) + space_w * (len(words) - 1)
        x = (W - total_w) / 2.0
        cy = y_base - th * 0.5

        for w in words:
            clean = w.strip(".,!?;:\"'").lower()
            ww = d.textlength(w, font=font)
            if self.is_marvel:
                if clean in KEYWORDS_MARVEL_CYAN:
                    fill = (80, 230, 255, 255)
                elif clean in KEYWORDS_MARVEL_GOLD:
                    fill = (255, 205, 45, 255)
                else:
                    fill = (255, 255, 255, 255)
            elif clean in KEYWORDS_RED:
                fill = (255, 48, 48, 255)
            elif clean in KEYWORDS_YEL:
                fill = (255, 222, 40, 255)
            else:
                fill = (255, 255, 255, 255)
            d.text((x, cy), w, font=font, fill=fill, stroke_width=sw, stroke_fill=(5, 5, 8, 255))
            x += ww + space_w

    def draw_tbc_card(self, im: Image.Image, t_rel: float, dur: float, sub: str = "FOLLOW FOR PART 2",
                      title: str = "TO BE CONTINUED"):
        W, H = self.W, self.H
        im.paste((2, 2, 4), (0, 0, W, H))
        d = ImageDraw.Draw(im, "RGBA")
        f = get_font("impact", int(W * (0.098 if self.portrait else 0.056)))
        txt = title
        tw, th = text_wh(d, txt, f, 4)
        while tw > W * 0.88:
            f = get_font("impact", f.size - 4)
            tw, th = text_wh(d, txt, f, 4)
        x = (W - tw) // 2
        y = int(H * 0.47 - th * 0.5)
        flick = 1.0 if (int(t_rel * 24) % 11 not in (0, 1)) else 0.55
        # outer glow (gold for Marvel, red for horror)
        glow_c = (int(185 * flick), int(122 * flick), 16, 225) if self.is_marvel else (int(140 * flick), 10, 14, 220)
        sub_c = (255, 198, 48, 0) if self.is_marvel else (255, 45, 45, 0)
        for ox, oy in ((-4, 0), (4, 0), (0, -4), (0, 4)):
            d.text((x + ox, y + oy), txt, font=f, fill=glow_c)
        d.text((x, y), txt, font=f, fill=(int(248 * flick), int(248 * flick), int(250 * flick), 255),
               stroke_width=3, stroke_fill=(0, 0, 0, 255))
        if sub:
            fs = get_font("mono", int(W * (0.031 if self.portrait else 0.018)))
            sw2 = text_wh(d, sub, fs)[0]
            alpha = int(235 * (0.5 + 0.5 * min(1.0, t_rel / 0.35)))
            d.text(((W - sw2) // 2, y + th + int(H * 0.035)), sub, font=fs,
                   fill=(sub_c[0], sub_c[1], sub_c[2], alpha),
                   stroke_width=1, stroke_fill=(0, 0, 0, 200))
        # Analog VHS noise line
        if int(t_rel * 24) % 5 == 0:
            ly = int((t_rel * 700) % H)
            d.rectangle([0, ly, W, ly + 3], fill=(180, 180, 190, 40))


def make_caption_chunks(narr_items: list[dict]) -> list[dict]:
    """Split narration items into 2-3 word kinetic caption chunks timed by word weights."""
    out = []
    for it in narr_items:
        words = (it.get("text") or "").split()
        if not words:
            continue
        t0 = float(it["start"])
        ndur = float(it.get("speech_dur") or it.get("dur") or 2.5)
        t_end = t0 + ndur
        groups = []
        cur = []
        for w in words:
            cur.append(w)
            if len(cur) >= 3 or (len(cur) == 2 and sum(len(x) for x in cur) >= 13) or w.endswith((".", "?", "!")):
                groups.append(cur)
                cur = []
        if cur:
            if groups and len(cur) == 1 and sum(len(x) for x in groups[-1]) + len(cur[0]) <= 14:
                groups[-1].extend(cur)
            else:
                groups.append(cur)
        weights = [max(1.0, sum(len(w) for w in g) ** 0.85) for g in groups]
        tot_w = sum(weights) or 1.0
        cur_t = t0
        for g, wgt in zip(groups, weights):
            gd = ndur * (wgt / tot_w)
            # word-level approx timings inside chunk
            ww = [max(1, len(x)) for x in g]
            tw_sum = sum(ww)
            wt = []
            ct = cur_t
            for wlen in ww:
                seg = gd * (wlen / tw_sum)
                wt.append((ct, ct + seg))
                ct += seg
            out.append({
                "text": " ".join(g),
                "t0": cur_t,
                "t1": cur_t + gd + 0.05,
                "wtimes": wt,
            })
            cur_t += gd
    out.sort(key=lambda c: c["t0"])
    # Prevent overlap spill into next chunk
    for i in range(len(out) - 1):
        out[i]["t1"] = min(out[i]["t1"], out[i + 1]["t0"] - 0.01)
    return out


def write_srt(narr_items: list[dict], dest: Path):
    def fmt(t):
        t = max(0.0, t)
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t % 60
        return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")
    lines = []
    for i, it in enumerate(narr_items, 1):
        t0 = float(it["start"])
        d = float(it.get("speech_dur") or it.get("dur") or 2.0)
        lines.append(f"{i}\n{fmt(t0)} --> {fmt(t0 + d + 0.12)}\n{it.get('text', '')}\n")
    Path(dest).write_text("\n".join(lines), encoding="utf-8")
