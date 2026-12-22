# Cookies Update Bot

This bot refreshes a YouTube browser session, stores the resulting cookies in the
`YT_COOKIES_B64` GitHub Actions secret, and runs the workflow that updates
`cookies.txt` on Render.

## GitHub secrets

In **Settings > Secrets and variables > Actions**, add:

- `RENDER_API_KEY`: a Render API key.
- `RENDER_SERVICE_ID`: the Render service ID (not the public service URL).
- `YT_COOKIES_B64`: optional; created automatically by `refresh_cookies.py`.

`YT_COOKIES` is also accepted by the workflow as a raw Netscape cookies.txt value,
but `YT_COOKIES_B64` is preferred.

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
