# ViralForge website

Dashboard (`index.html`, no build step) + optional Vercel serverless auth
functions (`api/auth/`, free tier) for one-click YouTube connect. It triggers
the automation through the GitHub Actions API from the visitor's browser.

## Put it online (pick one, browser only)

**Option A — Vercel (recommended, enables direct YouTube connect):** import
the repo (or drag this `website` folder) at vercel.com. Then:
1. Vercel project → Settings → Environment Variables: add
   `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (from Google Cloud OAuth).
2. In Google Cloud → your OAuth Web client → Authorized redirect URIs, add
   `https://YOUR-SITE.vercel.app/api/auth/callback`.
3. Press **Connect YouTube directly** on the site → sign in with Google →
   copy the token shown once into GitHub Secrets as `YOUTUBE_REFRESH_TOKEN`.

**Option B — Netlify (static only, no direct connect):** go to
app.netlify.com → Sites → drag the `website` folder onto the deploy area.
Use the OAuth Playground fallback on the page to get the token.

**Option C — GitHub Pages (static only):** in your ViralForge GitHub repo, copy
`website/index.html` to `docs/index.html`, then repo Settings → Pages →
Deploy from branch → `main` / `/docs`. Your site: `https://<owner>.github.io/<repo>/`.

## Using it

1. Complete the Connect checklist on the page (GitHub repo + Google/YouTube secrets).
2. Create a **fine-grained GitHub token** scoped to the ViralForge repo with
   **Actions: Read and write**, paste it into the dashboard (stored only in
   that browser's localStorage — the site has no backend).
3. Pick niche/voice/privacy → **Run today's video now**. The workflow runs in
   GitHub's cloud and uploads to YouTube (private by default).

Security: never put the YouTube refresh token or client secret into this page —
they belong only in the repo's GitHub Secrets.
