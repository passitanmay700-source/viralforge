---
name: ViralForge Auto
description: Run the ViralForge daily pipeline - scan viral trends in all categories, generate copyright-free animated videos (Shorts + long, photo visuals, topic hashtags, thumbnails, rotating male/female voices), upload to the user's YouTube channel, and verify every claim with measured evidence. Use for "viralforge", "make today's video", "auto upload video", "views/subscribers badhao", or daily content automation requests. Always apply the Lessons Learned section first.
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
3. Render first, verify, then upload — **both formats**, default 4 Shorts + 2 Long:
   - Dry run: `python scripts/run_daily.py --dry-run` (`--format/--shorts-count/--longs-count` to vary)
   - **Verification gates — never claim done without these:**
     - Script words measured (Short ~150-180, Long ~500-700); if Short <110 words re-pick topic (length guard already does up to 5 tries).
     - Duration/resolution probed from the actual file (`ffmpeg -i`): Short ~60s 1080x1920, Long ~3-5 min 1920x1080, with AAC audio. Estimates from word counts are NOT verification.
     - Extract a frame (`ffmpeg -ss N -frames:v 1`) and visually check it has a photo + readable text + animation is plausible; static gradient slides are a known failure (see Lessons).
     - `output/metadata_{shorts,long}.json`: title, hashtags (category-aware), image_sources credited, voice recorded.
   - Live upload is a separate claim from render success: only report `https://youtu.be/<id>` links returned by the upload step (or in run logs/`uploaded.json`). Dry-run success proves rendering, not uploading. Green Actions icon alone does not prove which privacy/dry-run inputs were used.
   - Upload: `python scripts/run_daily.py` (scheduled privacy from `UPLOAD_PRIVACY` var, default `private`; manual dispatch privacy input overrides for that run only).
4. If the user wants fully unattended daily runs with no PC on, point them to
   the GitHub Actions setup in `<root>/README.md` (browser-only setup;
   scheduling is `.github/workflows/daily.yml`, cron `30 3 * * *` UTC).

## Lessons Learned (each cost real time — do not repeat)

1. **Too-short videos (17s) happened twice.** Root causes: RSS-summary-only scripts (~40 words), headline-repeating summaries, Google-News-only picks with no fetchable article, and per-topic fact caps set too low. Fixes in code: html-unescape + overlap filtering, cited-article sentence extraction (with whole-page fallback), prefer direct publisher links over Google redirects, length guards that re-pick/extend until word targets are met. Always measure words AND probed duration; word-count math alone gave wrong promises (predicted 69s/3.5min, actual renders were 28s/2:27 before the fix).
2. **Unverified feeds fail silently.** BBC DNS failed locally, Guardian returned 403. Test every feed/endpoint live from the actual environment before recommending it; code must tolerate per-feed failure. NPR/Al Jazeera/Openverse were verified live; keep verification current when networks/runners change.
3. **Static gradient slides = boring, low reach.** Upgrade path used: free-license photo per scene (Openverse → Wikimedia fallback, attribution in description), darkened + text shadow, slow zoompan animation + fades per scene. Verify with an extracted frame, not by assumption.
4. **Dotfolders don't upload by drag-and-drop.** `.github/`, `.opencode/`, `.env.example`, `.gitignore` were silently skipped when the user dragged the whole folder to GitHub. After any upload, verify the remote tree via API/raw URLs (e.g. `.github/workflows/daily.yml` must exist) and upload dot-paths separately via targeted upload URLs (`/upload/main/.github/workflows`).
5. **Manual dispatch ≠ schedule.** Selecting privacy/format in a manual run does NOT change scheduled runs. Schedule uses repository Variables (`UPLOAD_PRIVACY`, `SHORTS_PER_DAY`, `LONGS_PER_DAY`, `VIDEO_FORMAT`); dispatch inputs override only that run. State which mode you changed, every time.
6. **GitHub "Run workflow" has two buttons.** Users click the dropdown opener and think they ran it. Verify via Actions API (`GET .../actions/runs`) that a new run_number/status appeared; never trust "I pressed it" alone.
7. **Env vars need redeploy + live test.** Adding Vercel env vars does not update already-deployed functions. Redeploy, then curl the endpoint (`/api/auth/start` should 302 to Google; callback with fake code distinguishes missing-secret vs present-secret without exposing secrets).
8. **Secrets discipline:** Client ID is public-ish (appears in OAuth URLs); Client Secret, refresh tokens, PATs are never pasted in chat, frontend code, or this skill. Correct homes: GitHub Secrets (YouTube refresh/client), Vercel env (Google client for auth functions). If a user pastes a secret, tell them to rotate it.
9. **Embedded/app browsers get blocked by Google sign-in** ("browser may not be secure"). Use the user's normal browser for Google/GitHub logins; agent drives only public pages and the app browser. Never ask for credentials.
10. **Growth honesty:** hooks (first-3-seconds), hashtags, thumbnails, viral topic scoring, posting time, and consistency improve odds; none guarantees views/subscribers/monetization. Say this plainly, early, and don't let earlier overpromises ("~1 min", "3-5 min") stand when measurements differ — correct the record with actual probed numbers.
11. **User interaction style that works:** very simple Hinglish, ONE small step at a time, "type done" checkpoints, screenshots when stuck (ask for Windows+Shift+S capture and pinpoint the exact button visible in it). Long multi-step instructions caused repeated stalls.
12. **Quota math before promising counts:** YouTube Data API default 10,000 units/day ÷ 1,600/upload ≈ 6 uploads/day max. Daily plan 4 Shorts + 2 Long = 6 fits exactly; manual test runs in the same Pacific quota day consume the same budget — prefer dry-run for tests.

## Fixes

- Missing ffmpeg locally: install it, or use the GitHub Actions run (ubuntu
  runners include ffmpeg + fonts).
- Missing Pillow/edge-tts/etc.: `pip install -r requirements.txt`.
- Upload auth errors: re-issue the refresh token via the OAuth Playground
  steps in README.md; never handle the token in chat.
- Uploaded repo missing dot-paths: upload separately via targeted URLs and
  verify with `raw.githubusercontent.com/...` fetches (Lesson 4).
- "Server setup missing" on live site: env var absent OR added after last
  deploy — check list, add, redeploy, curl-test the endpoint (Lesson 7).
- Scheduled videos private when public was expected: set repo Variable
  `UPLOAD_PRIVACY=public`; manual-run choices don't persist (Lesson 5).
