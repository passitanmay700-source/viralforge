// Vercel serverless function: GET /api/auth/callback
// Google redirects here after sign-in. Exchanges the code server-side
// (client secret stays in Vercel env vars) and shows the refresh token
// ONCE for pasting into GitHub Secrets (YOUTUBE_REFRESH_TOKEN) — the
// secure storage the daily cloud workflow reads from.
function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}

function page(title, body) {
  return `<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<title>${esc(title)} — ViralForge</title>
<style>body{font-family:Segoe UI,system-ui,sans-serif;background:#070b14;color:#eef2f8;max-width:640px;margin:60px auto;padding:0 20px;line-height:1.55}
.card{background:#111a2e;border:1px solid #22304d;border-radius:16px;padding:28px}
.btn{display:inline-block;background:linear-gradient(135deg,#ff2d55,#b91c1c);color:#fff;font-weight:700;border:0;border-radius:10px;padding:12px 20px;cursor:pointer;text-decoration:none}
.token{word-break:break-all;background:#05080f;border:1px solid #22304d;border-radius:10px;padding:14px;font-family:Consolas,monospace;font-size:.85rem;color:#fbbf24}
a{color:#7dd3fc}</style></head><body><div class="card">${body}</div></body></html>`;
}

module.exports = async (req, res) => {
  const host = req.headers.host || '';
  const proto = req.headers['x-forwarded-proto'] || 'https';
  const url = new URL(req.url, `https://${host}`);
  const code = url.searchParams.get('code');
  const state = url.searchParams.get('state') || '';
  const error = url.searchParams.get('error');

  // Recover repo (owner/name) carried through the start cookie, if any.
  let repo = '';
  const cookie = req.headers.cookie || '';
  const m = cookie.match(/(?:^|;\s*)vf_oauth=([^;]*)/);
  if (m) {
    const decoded = decodeURIComponent(m[1]);
    const dot = decoded.indexOf('.');
    const cookieState = dot >= 0 ? decoded.slice(0, dot) : decoded;
    if (dot >= 0) repo = decoded.slice(dot + 1);
    if (cookieState && state && cookieState !== state) {
      res.statusCode = 400;
      res.setHeader('Content-Type', 'text/html; charset=utf-8');
      return res.end(page('Session mismatch', '<h2>Sign-in session mismatch</h2><p>Please go back to ViralForge and press “Connect YouTube directly” again.</p>'));
    }
  }

  if (error || !code) {
    res.statusCode = 400;
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    return res.end(page('Connection cancelled', `<h2>Connection not completed</h2><p>${esc(error || 'No authorization code was returned.')}</p><p>Go back to ViralForge and try again.</p>`));
  }

  const clientId = process.env.GOOGLE_CLIENT_ID || process.env.YOUTUBE_CLIENT_ID;
  const clientSecret = process.env.GOOGLE_CLIENT_SECRET || process.env.YOUTUBE_CLIENT_SECRET;
  if (!clientId || !clientSecret) {
    res.statusCode = 500;
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    return res.end(page('Setup missing', '<h2>Server setup missing</h2><p>Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in the Vercel project environment variables.</p>'));
  }

  let tokenResp;
  try {
    tokenResp = await fetch('https://oauth2.googleapis.com/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        code,
        client_id: clientId,
        client_secret: clientSecret,
        redirect_uri: `${proto}://${host}/api/auth/callback`,
        grant_type: 'authorization_code',
      }).toString(),
    });
  } catch (e) {
    res.statusCode = 502;
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    return res.end(page('Connection failed', `<h2>Could not reach Google</h2><p>${esc(e.message || 'Network error')}. Please go back to ViralForge and try connecting again.</p>`));
  }
  const data = await tokenResp.json().catch(() => ({}));

  if (!tokenResp.ok || !data.refresh_token) {
    res.statusCode = 502;
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    return res.end(page(
      'Token exchange failed',
      `<h2>Could not finish connecting</h2><p>Google responded: ${esc(data.error_description || data.error || tokenResp.status)}</p>
       <p>Common cause: the redirect URI <code>${esc(proto)}://${esc(host)}/api/auth/callback</code> is not added to your Google OAuth client (APIs &amp; Services → Credentials → your Web client → Authorized redirect URIs).</p>`
    ));
  }

  const token = data.refresh_token;
  const secretsLink = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo)
    ? `<p><a href="https://github.com/${esc(repo)}/settings/secrets/actions" target="_blank" rel="noopener">→ Open GitHub Secrets for ${esc(repo)}</a></p>`
    : '<p>Open your repo on GitHub → Settings → Secrets and variables → Actions.</p>';

  res.statusCode = 200;
  res.setHeader('Content-Type', 'text/html; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.end(page('YouTube connected', `
    <h2>✅ YouTube connected</h2>
    <p>Google approved the upload connection. Copy this refresh token <b>once</b> into your GitHub repo as a secret named <code>YOUTUBE_REFRESH_TOKEN</code> (alongside <code>YOUTUBE_CLIENT_ID</code> and <code>YOUTUBE_CLIENT_SECRET</code>). The daily cloud workflow reads it from there — your PC never needs to stay on.</p>
    <p class="token" id="tok">${esc(token)}</p>
    <p><button class="btn" onclick="navigator.clipboard&&navigator.clipboard.writeText(document.getElementById('tok').textContent);this.textContent='Copied ✓'">Copy token</button></p>
    ${secretsLink}
    <p><b>Security:</b> treat this token like a password. It is shown only here and is not stored by the website after this page. Close this tab after copying. Never paste tokens into chats or code files.</p>
    <p>Next: back in ViralForge, run a test (Test mode on), then your daily Short + long video upload automatically.</p>
  `));
};
