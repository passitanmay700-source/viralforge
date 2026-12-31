# Blender 3D Cinematic Horror + Character VFX

ViralForge now has two Blender-powered pipelines:

1. **Flagship `cinematic` style — full-3D animated Blender movies** (default for Shorts and Longs)
2. **Sprite pipeline for legacy `roblox` / `stickman` styles** (pre-rendered Blender character PNGs on 2D scenes)

---

## 1. Flagship `cinematic` style (full-3D Blender EEVEE scenes)

Instead of putting flat sprites on slides, `cinematic` renders **entire 3D scenes in Blender**
with animated blocky avatars, real 3D lighting, volumetric fog, reflective wet floors, bevelled
geometry, procedural PBR materials and practical lights — then applies a film-style post pipeline
in Python and mixes original horror sound design.

### Files

| File | Role |
|---|---|
| `scripts/blender_rig_lib.py` | Blocky Roblox-style 3D character rigs built in Blender (torso, head, limbs, face expressions, hair/hats/accessories, pose solver for `idle`, `walk`, `run`, `point`, `shock`, `scared`, `cower`, `reach`, `jump`, `fall`, `look_back`, `stand_stare`, `turn`, `dance`) |
| `scripts/blender_set_lib.py` | Full 3D horror sets: **hallway** (lockers, flickering fluorescent tubes, wet reflective floor, red exit door), **bedroom** (bed, PC desk + glowing monitor, chair, window blinds, bedroom door), **forest** (procedural trees, ground mist, moonlight), **street** (asphalt, streetlamps, cars, rain, houses), **climax** (monolith arena, glowing red portal ring, embers) |
| `scripts/cinematic_stories.py` | 12 original horror screenplays (`midnight_door`, `thirteenth_player`, `server_zero`, `dont_answer_name`, `room_404`, `obby_floor`, `last_player_lobby`, `bus_3am`, `avatar_mirror`, `forest_camp`, `deleted_account`, `zero_life`), each with beats, camera directions, SFX cues, moods and hook text. `pick_cinematic_topic(seed_offset, exclude_ids)` picks a story without repeats |
| `scripts/blender_story_render.py` | Runs **inside Blender** (`--background --python ... -- --spec spec.json`). Builds the requested sets + actor rigs once, then steps every shot/frame setting camera (`loc`/`target`, lens, f-stop DOF), actor positions/rotations/actions/faces, progressive door opening, light energy/flicker and volumetrics, and renders 3D PNG frames with EEVEE + AgX |
| `scripts/cinematic_roblox.py` | Director/orchestrator: story selection, beat timing budget, blocking (keeps actors/cameras out of furniture), subcut shot planning (OTS, close-up, low angle, POV, chase tracking, monitor insert, portal climax...), parallel TTS, timeline + continuous animation clock, Blender subprocess management (timeout-safe, partial-render recovery, procedural fallback), thumbnail + SRT + chapters export, ffmpeg mux |
| `scripts/cine_post.py` | Post FX at 24 fps: mood LUT grade, saturation curve (hyper-red climax), bloom, vignette, film grain, chromatic aberration, glitch slice displacement, impact flash/negative frames, particles (dust/rain/embers), speed lines, camera shake, near-black dramatic `dip` cuts, plus crisp full-resolution typography: tilted 3-line `NEVER ENTER / AFTER / MIDNIGHT` hook stack, `SERVER TIME` + clock HUD, `PLAYER:` server panel + glowing `STATUS: DEAD`, pop-in word captions, `VIRALFORGE` watermark, and `TO BE CONTINUED` / `FOLLOW FOR PART 2` end cards |
| `scripts/cine_audio.py` | Procedural numpy sound design (D-minor/tritone dark drone bed, sub-bass booms, risers, whooshes, door creaks, stingers, glitch bursts, footsteps, rain, heartbeat, flatline), voice processing (entity voice deepened, reverberated and time-stretched `1.24x`), music ducking under speech, mastered to ~`-16.5 dBFS` mean / `-1.4 dBFS` peak |

### Local generation

Install Blender 4.2+ (tested on 4.5 LTS and 5.3), Python 3.10+ and the packages in `requirements.txt`
(`numpy`, `Pillow`, `edge-tts`, `imageio-ffmpeg`, `requests`...). `ffmpeg` is found on `PATH` or via `imageio-ffmpeg`.

```bash
# Short (9:16 vertical, <60s, guaranteed YouTube Shorts length)
# Windows (py launcher):
py scripts/run_daily.py --format shorts --style cinematic --shorts-count 1 --longs-count 0 --dry-run
# macOS / Linux:
python3 scripts/run_daily.py --format shorts --style cinematic --shorts-count 1 --longs-count 0 --dry-run

# Long (16:9 widescreen, 4-chapter compilation by default -> ~3-4 minutes)
py scripts/run_daily.py --format long --style cinematic --shorts-count 0 --longs-count 1 --dry-run

# Both (default --format is both; default --style is cinematic)
py scripts/run_daily.py --format both --shorts-count 1 --longs-count 1 --dry-run
```

Each video gets its own work folder `output/cine_<fmt>_<story_id>_<timestamp>/` containing:
`video.mp4` (1080×1920 or 1920×1080 at 24 fps, H.264 + AAC), `thumbnail.jpg`, `captions.srt`,
`chapters.json`, `narration.txt`, `mix.wav`, and `cine_work/spec.json`.
`make_video()` also writes `output/metadata.json` and `output/metadata_<fmt>.json` with
Gaming category (`20`), Roblox-horror tags/hashtags, YouTube-valid chapter timestamps and a
fan-made / not-affiliated-with-Roblox disclaimer.

### Quality profiles & useful env vars

| Variable | Default | Notes |
|---|---|---|
| `CINEMATIC_QUALITY` | `high` locally, `cloud` when `GITHUB_ACTIONS=true` | `high` (540×960 / 960×540 3D, 16 samples, 12 fps 3D, DOF on), `cloud` (360×640 / 640×360 3D, 8 samples, 8 fps 3D, DOF off, volumetric tile 16, capped 1100 3D frames), `fast` (quick preview) |
| `BLENDER_PATH` | auto-detect | Full path to `blender` / `blender.exe` |
| `CINEMATIC_NARRATOR_VOICE` | passed `voice` / `en-US-GuyNeural` | Any `edge-tts` voice (`edge-tts --list-voices`) |
| `CINEMATIC_ENTITY_VOICE` | `en-US-ChristopherNeural` | Voice for in-story entity lines (further processed + stretched 1.24×) |
| `CINEMATIC_LONG_CHAPTERS` | `4` | Chapters per 16:9 Long compilation |
| `CINEMATIC_FPS_3D` | profile (`12` high / `8` cloud) | 3D render frame rate; post blends to 24 fps |
| `CINEMATIC_3D_W`, `CINEMATIC_3D_H` | profile | Override raw 3D render resolution |
| `CINEMATIC_OUT_SCALE` | `1.0` | Scale final output resolution (`0.5` for fast half-res tests) |
| `CINEMATIC_MAX_FRAMES_3D` | `9000` high / `1100` cloud | 3D frame budget guard (auto-lowers `fps_3d` if exceeded) |
| `CINEMATIC_BLENDER_TIMEOUT` | `10800` (3 h) | Hard wall-clock limit for Blender; kills process group even if Blender is silent |
| `CINEMATIC_ELEVENLABS` | `0` | `0` = always free edge-tts for cinematic (never uses `ELEVENLABS_API_KEY`); `1` = opt in to ElevenLabs |
| `WATERMARK_TEXT` | `VIRALFORGE` | Small top-left watermark |
| `KEEP_FRAMES` | `0` | `1` keeps `cine_frames3d/*.png` after mux |

**Timing guarantees:** Shorts always finish under 60 seconds (story body budget + near-black `dip`
+ `1.75s` TBC card). Entity lines use their post-stretch duration (`1.24×`) in the timeline so speech
never overlaps or spills past a beat. Across cuts, the 3D animation clock is globally continuous
(`t_anim = i / fps_3d`), so walk cycles never reset at camera cuts and characters never teleport.

### Cloud (GitHub Actions, no GPU)

Both `.github/workflows/daily.yml` (manual) and `.github/workflows/daily-matrix.yml`
(daily cron `45 3 * * *` UTC: 4 Shorts + 2 Longs on 6 parallel runners) default to
`style=cinematic` and `privacy=private`.

They install **portable Blender 4.5.9 LTS** (cached in `$HOME/opt/blender-4.5.9`) plus Mesa
software OpenGL (`libgl1-mesa-dri`, `libegl1`, ...) and `xvfb`. On Linux without a display or GPU,
`cinematic_roblox.py` automatically wraps Blender in `xvfb-run` and sets `LIBGL_ALWAYS_SOFTWARE=1`
(llvmpipe software rasterizer for EEVEE).

Honest performance expectations on free 4-vCPU GitHub-hosted runners (no GPU):
- Blender startup + shader compilation on llvmpipe takes several minutes **per shard process** (shards duplicate scene setup, but render frames in parallel).
- `cloud` profile renders at an HD-balanced `480×854` / `854×480` at 8 fps 3D, then upscales + sharpens to full 1080p before the full-res text overlays; 2 frame shards run concurrently by default.
- A Short typically takes **~25–75 minutes** per matrix leg; a 4-chapter Long takes **~1.5–3.5 hours** (job `timeout-minutes: 360`, Blender wall timeout 3 h via `CINEMATIC_BLENDER_TIMEOUT`). Use the `fast` quality or `CINEMATIC_LONG_CHAPTERS=2` for quicker first runs.
- Public GitHub repos get **free GitHub Actions minutes**; private repos consume included monthly minutes quickly.
- Partial renders (`>=1` frame, `<85%` complete on timeout/error) are filled from nearest rendered 3D frames and still produce a finished video. If Blender fails completely, a procedural 3D-style fallback renderer keeps the pipeline alive.
- Matrix legs use `seed-offset` (`0..5`) so all 6 parallel jobs pick **6 different horror stories** automatically.

---

## 1b. Parallel rendering & speed techniques (website → GitHub Actions)

The website control panel (`website/index.html` → `#control`) is the intended trigger:
its **🚀 Parallel Matrix** button dispatches `daily-matrix.yml`, and **Run custom batch**
dispatches `daily.yml`. Uploads happen only because that dispatched workflow runs
`run_daily.py`; privacy defaults to `private`.

There are **two levels of parallelism**:

1. **Video-level — 6 GitHub machines at once.** `daily-matrix.yml` runs 4 Shorts + 2 Longs
   as 6 separate matrix legs (`seed-offset` 0..5 → 6 different stories). Each runner renders
   exactly one video, so a slow Long never blocks the Shorts.
2. **Frame-level — Blender shards inside one runner.** `cinematic_roblox.py` splits the
   contiguous 3D frame range into `CINEMATIC_RENDER_SHARDS` disjoint ranges and launches one
   Blender process per shard (`blender_story_render.py --start A --end B`). Shards write
   disjoint `f_000xx.png` names into the same folder, so frames merge with zero copying.
   Each shard is pinned to `vCPU / shards` threads via `LP_NUM_THREADS`, `OMP_NUM_THREADS`,
   `OPENBLAS_NUM_THREADS`, … so `shards × threads ≈ vCPUs` (default **2 shards × 2 threads**
   on 4-vCPU cloud runners; **1 shard** on local GPU/EEVEE). Set
   `CINEMATIC_RENDER_SHARDS=1..4` (or the website's *Parallel Blender shards* selector) to tune.

A monitor thread per shard reads Blender output through a queue (silent shader compiles can
never block the wall-clock timeout), kills only its own process group on deadline, and — as
soon as the renderer prints `DONE rendered … frames` — terminates Blender after a 6 s grace
instead of waiting for Blender 5.x's multi-minute EEVEE teardown. Partial shard/frame output
still goes through the existing nearest-neighbour frame fill, and a total Blender failure
falls back to the procedural frame renderer, so a video is always produced.

**Other speed / quality decisions (all in code + the `cloud` profile):**

| Technique | Setting |
|---|---|
| HD-balanced internal 3D resolution | `480×854` / `854×480` (cloud), upscaled + sharpened to 1080×1920 / 1920×1080; override with `CINEMATIC_3D_W/H` or the website quality selector (`fast` 360p, `high` 540p) |
| Low 3D frame rate, smooth output | render 3D at 8 fps (cloud) / 12 fps (high), post blends/holds to 24 fps |
| EEVEE samples | 8 (cloud) / 6 (fast) / 16 (high) |
| Expensive effects off in software GL | DOF off, ray tracing off, bloom done in numpy, motion blur off |
| Volumetric fog cheap | tile `16`, 8 samples, no volumetric shadows, step rate 2.0, max 64 steps |
| Shadow lights limited | only `spot_main` + `rim` cast shadows (cloud) |
| Scene reuse | `use_persistent_data=True`, one shared lighting rig, set collection visibility toggles (no rebuild per shot) |
| Frame budget guard | auto-lowers `fps_3d` if `active_seconds × fps > max_frames` (cloud 1100) |
| PNG write speed | 8-bit RGB, compression 20 |
| CI environment | portable cached Blender 4.5.9 LTS, Mesa llvmpipe + `xvfb-run`, `LIBGL_ALWAYS_SOFTWARE=1` |
| Resilience | 2 h default Blender wall cap (`CINEMATIC_BLENDER_TIMEOUT`, workflows set 3 h), process-group kill + orphan `pkill`, nearest-frame fill, procedural fallback |

Honest expectation: frame sharding helps most on CPU/llvmpipe where independent frames avoid
intra-frame tile barriers; on a local GPU keep shards at 1 (multiple GL contexts contend).
Actual cloud time varies with runner load — the matrix + sharding + reduced cloud profile are
chosen so each leg stays inside the 6 h job limit.

---

## 2. Legacy sprite pipeline (`roblox` / `stickman` styles)

Prebuilt Blender character sprites are committed in `assets/blender_chars/` for instant use with
**zero Blender launch required** on legacy `roblox` runs:

- Presets: `greenhat`, `hero_school`, `bully` (mapped via `CHAR_MAP` for `school`, `casual`,
  `varsity`, `sport`, `denim`, `mom`, `demon`).
- 7 actions (`idle`, `walk`, `run`, `point`, `dance`, `jump`, `shock`) × 2–6 loop frames = **78 transparent PNGs**.
- Built by `scripts/blender_build_characters.py` with beveled/subsurf meshes, Principled PBR materials,
  AgX color management, orthographic camera, area key/fill + spot rim lights (Cycles shadow catcher for Cycles).
- Loaded via `scripts/blender_assets.py` -> `stickman.py` (`_load_blender_sprite`, alpha-cropped so feet sit on `ground_y`).
- `stickman.py` cinematic VFX caches vignette masks and split-tone gradients per resolution for fast rendering.

Regenerate / re-render sprites:

```bash
blender --background --python-exit-code 1 --python scripts/blender_build_characters.py -- \
  --out assets/blender_chars --all --size 384 --samples 16 --engine BLENDER_EEVEE
```

`BLENDER_CHARACTERS` toggle for legacy `roblox` style:
- `auto` (default): use pre-rendered sprites from `assets/blender_chars/` or `output/blender_chars/`; never launches Blender.
- `1`: render any missing character sprites via Blender first (`BLENDER_ENGINE`, default `CYCLES`), then use them.
- `0`: disable Blender sprites (pure procedural 2D characters + VFX).

## Honest limits

- These are **Roblox-inspired blocky 3D avatars with cinematic lighting, volumetric atmosphere and film post-FX**, not photoreal humans.
- Not affiliated with, endorsed by, or sponsored by Roblox Corporation. All story scripts, 3D geometry, lighting, music/SFX synthesis and post overlays are original; narration is neural TTS.
