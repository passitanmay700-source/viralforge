# Hosting ViralForge live — PC off, everything automatic

Goal state: your **website is live** (Vercel) and every day **GitHub's cloud**
(never your PC) makes the Short + long video and uploads to YouTube.

All steps are browser-only. Never share passwords or tokens with anyone/chat.

## Order matters — do them in this sequence

### 1. GitHub account + repo (the cloud engine)
1. Sign up / log in at <https://github.com> (free).
2. **New repository** → name `viralforge` → Public is fine (no secrets in code)
   → Create.
3. **Add file → Upload files** and upload everything from this project
   **except** `.venv/` and `output/`:
   `.github/`, `scripts/`, `website/`, `.opencode/`, `requirements.txt`,
   `README.md`, `HOSTING.md`, `.env.example`, `.gitignore`
4. Confirm `.github/workflows/daily.yml` exists in the repo (this file is the
   daily PC-off automation). Repo → **Actions** tab → enable workflows.

### 2. Deploy the website on Vercel (live URL + direct-connect backend)
1. Sign up / log in at <https://vercel.com> with the same GitHub account.
2. **Add New → Project** → import your `viralforge` repo.
3. **Root Directory: set to `website`** ← important, otherwise APIs won't deploy.
4. Deploy. You now have a live URL like `https://viralforge-xxx.vercel.app`.

### 3. Google / YouTube connection (your channel)
Detailed steps: main `README.md` → "Connect your YouTube account".
Short version:
1. <https://console.cloud.google.com> → create project → enable
   **YouTube Data API v3**.
2. OAuth consent screen: External, add yourself as Test user, scope
   `https://www.googleapis.com/auth/youtube.upload`.
3. Credentials → OAuth client ID → **Web application**, Authorized redirect
   URI: `https://YOUR-SITE.vercel.app/api/auth/callback`
   (use your real Vercel domain from step 2). Copy Client ID + Secret.

### 4. Wire the keys (each value goes only in its secure home)
| Value | Goes into |
|---|---|
| Google Client ID + Secret | **Vercel** project → Settings → Environment Variables as `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` (then redeploy) |
| Same Client ID + Secret | **GitHub repo** → Settings → Secrets and variables → Actions: `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` |
| Refresh token (next step) | Same GitHub Secrets page: `YOUTUBE_REFRESH_TOKEN` |

### 5. Direct-connect YouTube from your live website
1. Open your live Vercel URL → **Connect YouTube directly** (Connect section).
2. Sign in with the Google account that owns your YouTube channel → Allow.
3. Copy the refresh token shown once → paste into GitHub Secret
   `YOUTUBE_REFRESH_TOKEN` → close that page. (Fallback: OAuth Playground
   steps in `README.md`.)

### 6. Optional variables (GitHub repo → Secrets and variables → Variables)
- `UPLOAD_PRIVACY=private` (default; switch to `public` only when you trust the output)
- `VIDEO_FORMAT=both` (default Short + long)
- `TTS_VOICES=...` (default rotating male/female mix — see `.env.example`)
- `NEWS_QUERIES=...` (default everything viral — see `.env.example`)

### 7. Prove it runs with PC off
Repo → **Actions** → “ViralForge Daily” → **Run workflow** →
`dry_run=true` first (preview artifact), then a live run (private on YouTube).
After that, the schedule in `.github/workflows/daily.yml` runs daily at
03:30 UTC (~US evening) **even if your PC is off, asleep, or disconnected**.

## Daily output (verified locally)
- **Short:** ~1 min, 1080×1920, one viral topic
- **Long:** ~3–5 min, 1920×1080, top-5 viral roundup
- Voices rotate male/female daily; uploads start private for your review

## Troubleshooting
- **Connect button errors / 500:** Vercel env vars missing, or redirect URI in
  Google doesn't exactly match your Vercel domain + `/api/auth/callback`.
- **Workflow not listed:** `.github/workflows/daily.yml` not on the default
  branch, or Actions disabled in repo settings.
- **Upload 403/quota:** YouTube API not enabled, or >~6 uploads/day (we do 2).
- **Token revoked:** repeat step 5 and replace the GitHub secret.
