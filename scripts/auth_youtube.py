"""ONE-TIME helper (needs a browser once): get a YouTube refresh token.

Prefer the browser-only route in README (OAuth Playground - no PC software).
Use this script only if you are running locally:
  1. Put your Google "Desktop app" OAuth client file as client_secrets.json here.
  2. python scripts/auth_youtube.py
  3. Sign in in the browser that opens; token.json is saved locally.
Then either copy the refresh_token from token.json into GitHub Secrets
(YOUTUBE_REFRESH_TOKEN), or set GOOGLE_TOKEN_JSON when running manually.
NEVER paste a token into a chat.
"""
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

if __name__ == "__main__":
    flow = InstalledAppFlow.from_client_secrets_file("client_secrets.json", SCOPES)
    creds = flow.run_local_server(port=0)
    with open("token.json", "w", encoding="utf-8") as f:
        f.write(creds.to_json())
    print("Saved token.json. Refresh token (store ONLY in GitHub Secrets):")
    print(creds.refresh_token)
    _ = build("youtube", "v3", credentials=creds)  # smoke-check the connection
    print("Connection OK.")
