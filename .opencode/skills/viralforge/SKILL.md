---
name: ViralForge Auto
description: Run the ViralForge daily pipeline - scan news trends, generate a copyright-free AI Shorts video (script, TTS voice, generated visuals), upload to the user's YouTube channel. Use for "viralforge", "make today's video", "auto upload video", or daily content automation requests.
---

# ViralForge Auto

Project root = three directories up from this file (`.opencode/skills/viralforge/SKILL.md`).
Scripts live in `<root>/scripts/`. Never ask the user to paste API keys, refresh
tokens, or passwords into chat — credentials belong in env vars / GitHub Secrets.

## Guardrails (non-negotiable)

- Copyright-free only: generate original scripts, TTS narration, and generated
  visuals. Never download, clip, or re-upload other people's videos/audio.
- Default uploads to **private**. Only upload `public` when the user explicitly
  confirms that specific run.
- Cite the news source link in the video description (the pipeline does this).
- No guarantee of views/virality/monetization — say so plainly if asked.

## Workflow

1. Confirm prerequisites before uploading: `ffmpeg` on PATH (or the GitHub
   Actions workflow), Python deps installed, YouTube env vars set
   (`YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`) —
   check presence only, never print values.
2. Scan + pick a fresh topic:
   `python scripts/trend_scan.py` (uses `NEWS_QUERIES` env; default is
   everything viral across all categories, US English voice, viral-scored pick).
3. Render first, verify, then upload — **both formats** by default:
   - Dry run: `python scripts/run_daily.py --dry-run` (`--format shorts|long` for one)
   - Check `output/metadata_shorts.json` / `output/metadata_long.json` and that
     `output/latest_shorts/video.mp4` (~1 min, 1080x1920) and
     `output/latest_long/video.mp4` (~3-5 min, 1920x1080) exist with audio.
   - Upload: `python scripts/run_daily.py` (privacy from `UPLOAD_PRIVACY`,
     default `private`). Report the returned `https://youtu.be/<id>` links.
4. If the user wants fully unattended daily runs with no PC on, point them to
   the GitHub Actions setup in `<root>/README.md` (browser-only setup;
   scheduling is `.github/workflows/daily.yml`, cron `30 3 * * *` UTC).

## Fixes

- Missing ffmpeg locally: install it, or use the GitHub Actions run (ubuntu
  runners include ffmpeg + fonts).
- Missing Pillow/edge-tts/etc.: `pip install -r requirements.txt`.
- Upload auth errors: re-issue the refresh token via the OAuth Playground
  steps in README.md; never handle the token in chat.
