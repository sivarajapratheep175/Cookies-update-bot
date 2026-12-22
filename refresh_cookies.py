"""Keep a YouTube session in a local browser profile and push its cookies to GitHub.

  python refresh_cookies.py login   # once: you sign in by hand in a visible window
  python refresh_cookies.py         # later: headless refresh and upload
"""
import base64
import os
import sys
from pathlib import Path

import requests
from nacl import encoding, public
from playwright.sync_api import sync_playwright

PROFILE = Path(__file__).with_name("yt-profile")   # holds your login: keep private
SECRET = "YT_COOKIES_B64"
WORKFLOW = "update_cookies.yml"


def open_browser(p, headless):
    return p.chromium.launch_persistent_context(str(PROFILE), headless=headless)


def login():
    with sync_playwright() as p:
        ctx = open_browser(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.youtube.com")
        input("Sign in in the browser window, then press Enter here... ")
        ctx.close()


def to_netscape(cookies):
    lines = ["# Netscape HTTP Cookie File"]
    for c in cookies:
        domain = c["domain"]
        if not domain.lstrip(".").endswith("youtube.com"):
            continue
        prefix = "#HttpOnly_" if c["httpOnly"] else ""
        lines.append("\t".join([
            prefix + domain,
            "TRUE" if domain.startswith(".") else "FALSE",
            c["path"],
            "TRUE" if c["secure"] else "FALSE",
            str(max(int(c["expires"]), 0)),   # session cookies are -1
            c["name"],
            c["value"],
        ]))
    return "\n".join(lines) + "\n"


def read_cookies():
    if not PROFILE.exists():
        sys.exit("No saved profile. Run: python refresh_cookies.py login")
    with sync_playwright() as p:
        ctx = open_browser(p, headless=True)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://www.youtube.com", wait_until="domcontentloaded")
            page.wait_for_function("() => window.ytcfg", timeout=30_000)
            page.wait_for_timeout(5_000)   # let refreshed cookies arrive
            if not page.evaluate("() => window.ytcfg.get('LOGGED_IN')"):
                sys.exit("Signed out. Nothing uploaded. Run the login step again.")
            return to_netscape(ctx.cookies())
        finally:
            ctx.close()


def push_to_github(text):
    missing = [name for name in ("GH_REPO", "GH_TOKEN") if not os.getenv(name)]
    if missing:
        sys.exit("Missing environment variable(s): " + ", ".join(missing))

    repo = os.environ["GH_REPO"]   # e.g. yourname/cookie-updater
    api = f"https://api.github.com/repos/{repo}/actions"
    s = requests.Session()
    s.headers.update({
        "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })

    def call(method, url, **kwargs):
        r = s.request(method, url, timeout=30, **kwargs)
        if not r.ok:
            sys.exit(f"GitHub {method} failed: HTTP {r.status_code}")
        return r

    value = base64.b64encode(text.encode())
    if len(value) > 48_000:
        sys.exit("Cookie data is too large for a GitHub secret.")

    key = call("GET", f"{api}/secrets/public-key").json()
    box = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder()))
    encrypted = base64.b64encode(box.encrypt(value)).decode()

    call("PUT", f"{api}/secrets/{SECRET}",
         json={"encrypted_value": encrypted, "key_id": key["key_id"]})
    call("POST", f"{api}/workflows/{WORKFLOW}/dispatches",
         json={"ref": os.getenv("GH_BRANCH", "main")})
    print("Secret updated and Render workflow started.")


if __name__ == "__main__":
    if sys.argv[1:] == ["login"]:
        login()
    else:
        push_to_github(read_cookies())
