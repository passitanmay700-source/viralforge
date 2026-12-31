# ViralForge — daily AI videos, cloud-run, no PC needed

Every day, with **no PC switched on**: scan viral trends → write full-length scripts →
free neural voice (TTS, rotating male/female) → render **both** a vertical Short
(1080×1920, ~1 minute) **and** a widescreen long video (1920×1080, ~3–5 minute
roundup of the top 5 topics) → upload both to **your** YouTube channel.

**Copyright-free by construction:** scripts are freshly written from a cited news
headline, visuals are generated slides, voice is a free TTS voice. Nothing is
downloaded or “clipped” from other people's videos — re-uploading others' clips
gets copyright strikes and gets channels rejected from monetization.

> Honest limits (read this first):
> - **No system can guarantee “viral” or income.** This automates production/upload;
>   views still depend on topic, title, retention and luck.
> - **Monetization is YouTube's decision:** YouTube Partner Program needs
>   1,000 subs + 4,000 public watch-hours (or 10M Shorts views in 90 days),
>   AdSense approval, and a policy review. Low-effort mass AI content can be
>   rejected as “reused content” — improve scripts/prompts and add real value.
> - **Upload quota:** the free YouTube API allows 10,000 units/day; one upload
>   costs ~1,600 units, so ~6 uploads/day max. Default here: **4 Shorts + 2 Long = 6/day**
  (change with GitHub Variables `SHORTS_PER_DAY` / `LONGS_PER_DAY`).
> - Uploads start **private**. Review in YouTube Studio, then flip to public
>   yourself (or set `UPLOAD_PRIVACY=public` later).

## Targeting: everything viral (all types, no specific niche) — defaults already set
- **Topics:** trending/viral headlines across **all** categories — entertainment,
  sports, technology, business, science, health and general trending stories.
  The daily picker scores headlines for click/share potential (numbers, records,
  questions, surprising events) and rotates among the top scorers.
- **Language/voice:** US English, with a **daily-rotating male/female voice mix**
  (Guy, Aria, Jenny, Christopher) so videos don't all sound like one narrator.
  Set `TTS_VOICES` to a single voice in GitHub Variables for one narrator only.
- **Posting time:** 03:30 UTC ≈ 11:30pm US Eastern / 8:30pm US Pacific (US evening).
- Want a specific niche instead? Just set the `NEWS_QUERIES` variable in GitHub
  (e.g. only finance, only cricket, only tech) — the website's control panel has presets.
- Honest caveat: broad entertainment/sports topics usually pay lower RPM than
  finance, but reach viral volume faster. You also cannot *force* YouTube to show
  videos only in one country — RPM depends on where actual viewers are. Shorts RPM
  is much lower than long-form RPM in any niche.

## One-time setup — browser only, ~15 minutes, then no PC needed

### 1. Create the cloud runner (GitHub, free tier)
1. Create a free account at github.com and a **new public/private repository**.
2. Upload this project's files **except** `.venv/`, `output/`, `.env`:
   `.github/`, `scripts/`, `requirements.txt`, `README.md`
   (GitHub web UI: “uploading an existing file” / drag-and-drop works).
3. Repo **Settings → Actions → General → Workflow permissions**: allow actions.
   GitHub's free tier includes monthly Actions minutes — this job runs a few
   minutes/day. Check current limits at github.com/pricing.

### 2. Connect your YouTube account (Google Cloud, browser only)
1. Go to console.cloud.google.com → create a project.
2. **APIs & Services → Library → enable “YouTube Data API v3”.**
3. **APIs & Services → OAuth consent screen**: External, app name = your channel
   name, add your own Google account as a **Test user** (until the app is
   verified, only test users can authorize — that's fine, it's your channel).
   Scopes: add `https://www.googleapis.com/auth/youtube.upload`.
4. **Credentials → Create credentials → OAuth client ID → Web application**
   (or Desktop). Copy the **Client ID** and **Client secret**.
   For a Web client, add an authorized redirect URI:
   `https://developers.google.com/oauthplayground/`

### 3. Get the refresh token (browser only — OAuth Playground)
1. Open https://developers.google.com/oauthplayground/
2. Gear icon → check “Use your own OAuth credentials” → paste Client ID/Secret.
3. Left panel → find **YouTube Data API v3** → pick
   `https://www.googleapis.com/auth/youtube.upload` → **Authorize APIs** →
   sign in with the channel Google account → **Exchange authorization code for tokens**.
4. Copy the **refresh token**. Treat it like a password.

**Or use the website's direct-connect button:** deploy `website/` to Vercel
(free), set `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` env vars in Vercel, add
redirect URI `https://YOUR-SITE.vercel.app/api/auth/callback` to your Google
OAuth web client, then press **Connect YouTube directly** on the website —
Google sign-in opens in the browser and the token is shown once to paste into
GitHub Secrets. (A static page alone cannot do this step securely — the
client secret must stay server-side, hence the tiny Vercel functions in
`website/api/auth/`.)

### 4. Give the cloud the keys (GitHub Secrets — never share these in chat)
Repo **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Value |
|---|---|
| `YOUTUBE_CLIENT_ID` | from step 2 |
| `YOUTUBE_CLIENT_SECRET` | from step 2 |
| `YOUTUBE_REFRESH_TOKEN` | from step 3 |

Optional **Variables** tab: `UPLOAD_PRIVACY=private` (default),
`NEWS_QUERIES` (default: everything-viral list in `.env.example`),
`TTS_VOICES` (default: male/female rotating mix, see `.env.example`).

### 5. First test
Repo **Actions** tab → “ViralForge Daily” → **Run workflow** →
check “Make the video but do NOT upload” first. Download the artifact to preview.
Then run again without dry-run; the video appears in YouTube Studio as **Private**.
Review it, then make it public yourself. The daily schedule (`30 3 * * *` UTC in
`.github/workflows/daily.yml`) then runs on its own — no PC, no phone apps open.

## Optional upgrades (still no PC)
- **Better scripts:** add a free/paid LLM API key as GitHub Secret `LLM_API_KEY`
  (any OpenAI-compatible API; set `LLM_BASE_URL`/`LLM_MODEL` variables). Without
  it, template scripts from headlines are used.
- **Your niche:** change `NEWS_QUERIES` (e.g. `cricket,stock market India,bollywood`)
  and `TTS_VOICE` (many languages are available in edge-tts).
- **More runs/day:** edit the cron in `daily.yml` — stay under the API quota above.

## Files
- `scripts/trend_scan.py` — free Google News RSS scan, de-duplicates used topics
- `scripts/make_video.py` — script + TTS voice + generated slides + ffmpeg render
- `scripts/upload_youtube.py` — YouTube Data API v3 upload (private by default)
- `scripts/run_daily.py` — the daily pipeline, both formats (`--format shorts|long|both`, `--dry-run` = render only)
- `scripts/auth_youtube.py` — optional local one-time auth helper
- `.opencode/skills/viralforge/SKILL.md` — OpenCode skill wrapper for on-demand runs
- `website/index.html` — static dashboard (connect accounts, pick USA niche, press Run to trigger the cloud workflow). Deploy free via Netlify drag-drop or GitHub Pages (`/docs`) — see `website/README.md`
- `HOSTING.md` — go-live checklist: GitHub (cloud engine) → Vercel (website + direct connect) → Google/YouTube → daily PC-off automation

## Troubleshooting
- **403 / quota**: too many uploads today, or the API wasn't enabled.
- **`redirect_uri_mismatch`**: add the Playground redirect URI to the OAuth client.
- **Workflow not in Actions tab**: ensure `.github/workflows/daily.yml` was uploaded
  to the repo root on the default branch.
- **Token revoked**: repeat step 3 and replace the `YOUTUBE_REFRESH_TOKEN` secret.
