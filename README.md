# Cookies Update Bot

This bot refreshes a YouTube browser session, stores the resulting cookies in the
`cookies/youtube-cookies-update-bot` Firestore document, stores them in the
`YT_COOKIES_B64` GitHub Actions secret, and runs the workflow that updates
`cookies.txt` on Render.

The Firestore document uses a `cookies` string field containing Netscape
`cookies.txt` data. The bot loads it before opening YouTube and updates it after a
successful refresh. If Firestore is unavailable or the field is empty, it tries
`YT_COOKIES_B64`, then `YT_COOKIES`, then the local `yt-profile` browser session.

## GitHub secrets

In **Settings > Secrets and variables > Actions**, add:

- `RENDER_API_KEY`: a Render API key.
- `RENDER_SERVICE_ID`: the Render service ID (not the public service URL).
- `YT_COOKIES_B64`: optional; created automatically by `refresh_cookies.py`.

`YT_COOKIES` is also accepted by the workflow as a raw Netscape cookies.txt value,
but `YT_COOKIES_B64` is preferred.

## Render environment

Set these variables in the Render service environment (and locally if you run
`refresh_cookies.py` outside Render):

- `FIREBASE_PROJECT_ID`: the Google Cloud project ID.
- `FIREBASE_CLIENT_EMAIL`: the service account email.
- `FIREBASE_PRIVATE_KEY`: the service account private key; preserve the key's
  literal `\n` sequences when adding it as an environment variable.

Grant the service account permission to read and write Firestore documents
(for example, the **Cloud Datastore User** role), and ensure Firestore is enabled
in the project. Keep the private key out of source control; do not commit a
service-account JSON file.

## Local setup

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m playwright install chromium
```

Set your GitHub repository and token in PowerShell:

```powershell
$env:GH_REPO = "your-name/Cookies-update-bot"
$env:GH_TOKEN = "github_pat_..."
```

The token needs repository Actions secrets permission and a workflow write scope.
Sign in interactively once:

```powershell
.venv\Scripts\python refresh_cookies.py login
```

Refresh and upload the cookies:

```powershell
.venv\Scripts\python refresh_cookies.py
```

The saved browser profile is in `yt-profile/` and is excluded by `.gitignore`.
Never commit it or the cookie secret.
