// Vercel serverless function: GET /api/auth/start
// Redirects the browser to Google sign-in for YouTube upload access.
// Required env vars (set in Vercel project settings, never in frontend code):
//   GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET
// Optional query param: ?repo=owner/name — carried through to the callback
// page so it can deep-link to that repo's GitHub Secrets page.
const crypto = require('crypto');

module.exports = (req, res) => {
  const clientId = process.env.GOOGLE_CLIENT_ID || process.env.YOUTUBE_CLIENT_ID;
  if (!clientId) {
    res.statusCode = 500;
    res.setHeader('Content-Type', 'text/plain; charset=utf-8');
    return res.end('Setup missing: set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in Vercel env vars. See website/README.md.');
  }
  const proto = req.headers['x-forwarded-proto'] || 'https';
  const host = req.headers.host || '';
  const redirectUri = `${proto}://${host}/api/auth/callback`;

  const url = new URL(req.url, `https://${host}`);
  const repoRaw = url.searchParams.get('repo') || '';
  const repo = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repoRaw) ? repoRaw : '';

  const state = crypto.randomBytes(16).toString('hex');
  const cookieVal = encodeURIComponent(repo ? `${state}.${repo}` : state);
  res.setHeader('Set-Cookie', `vf_oauth=${cookieVal}; HttpOnly; Path=/; Max-Age=600; SameSite=Lax`);

  const params = new URLSearchParams({
    client_id: clientId,
    redirect_uri: redirectUri,
    response_type: 'code',
    scope: 'https://www.googleapis.com/auth/youtube.upload',
    access_type: 'offline',
    prompt: 'consent',
    state,
  });
  res.statusCode = 302;
  res.setHeader('Location', `https://accounts.google.com/o/oauth2/v2/auth?${params.toString()}`);
  res.end();
};
