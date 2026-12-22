"""Keep a YouTube session in a local browser profile and push its cookies to GitHub.

  python refresh_cookies.py login   # once: you sign in by hand in a visible window
  python refresh_cookies.py         # later: headless refresh and upload
"""
import base64
import binascii
import logging
import os
import sys
from pathlib import Path

import requests
from nacl import encoding, public
from playwright.sync_api import Error as PlaywrightError, sync_playwright

PROFILE = Path(__file__).with_name("yt-profile")   # holds your login: keep private
SECRET = "YT_COOKIES_B64"
WORKFLOW = "update_cookies.yml"
FIRESTORE_COLLECTION = "cookies"
FIRESTORE_DOCUMENT = "youtube-cookies-update-bot"

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def open_browser(p, headless):
    return p.chromium.launch_persistent_context(str(PROFILE), headless=headless)


def login():
    with sync_playwright() as p:
        ctx = open_browser(p, headless=False)
        try:
            load_available_cookies(ctx, allow_empty=True)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://www.youtube.com")
            input("Sign in in the browser window, then press Enter here... ")
            cookie_text = to_netscape(ctx.cookies())
            if has_cookie_rows(cookie_text):
                write_firestore_cookies(cookie_text)
            else:
                logger.warning("No YouTube cookies found to save to Firestore.")
        finally:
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


def has_cookie_rows(text):
    return any(
        line and (not line.startswith("#") or line.startswith("#HttpOnly_"))
        for line in text.splitlines()
    )


def parse_netscape(text):
    cookies = []
    for line in text.splitlines():
        http_only = line.startswith("#HttpOnly_")
        if line.startswith("#") and not http_only:
            continue
        if http_only:
            line = line[len("#HttpOnly_"):]

        fields = line.split("\t")
        if len(fields) != 7:
            raise ValueError("Cookie data is not in Netscape cookies.txt format")

        domain, include_subdomains, path, secure, expires, name, value = fields
        cookie = {
            "secure": secure.upper() == "TRUE",
            "httpOnly": http_only,
            "name": name,
            "value": value,
        }
        if include_subdomains.upper() == "TRUE":
            cookie["domain"] = domain
            cookie["path"] = path
        else:
            scheme = "https" if cookie["secure"] else "http"
            cookie["url"] = f"{scheme}://{domain.lstrip('.')}{path}"
        expiry = int(expires)
        if expiry > 0:
            cookie["expires"] = expiry
        cookies.append(cookie)

    if not cookies:
        raise ValueError("Cookie data contains no cookies")
    return cookies


def get_firestore_client():
    required = ("FIREBASE_PROJECT_ID", "FIREBASE_CLIENT_EMAIL", "FIREBASE_PRIVATE_KEY")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        logger.warning(
            "Firestore is not configured; missing %s. Using local or environment cookies.",
            ", ".join(missing),
        )
        return None

    try:
        import firebase_admin
        from firebase_admin import credentials, firestore
        from firebase_admin.exceptions import FirebaseError
        from google.api_core.exceptions import GoogleAPIError
        from google.auth.exceptions import GoogleAuthError
    except ImportError as error:
        logger.warning("Firestore support is unavailable: %s", error)
        return None

    project_id = os.environ["FIREBASE_PROJECT_ID"]
    try:
        try:
            app = firebase_admin.get_app()
        except ValueError:
            service_account = {
                "type": "service_account",
                "project_id": project_id,
                "client_email": os.environ["FIREBASE_CLIENT_EMAIL"],
                "private_key": os.environ["FIREBASE_PRIVATE_KEY"].replace("\\n", "\n"),
                "token_uri": "https://oauth2.googleapis.com/token",
            }
            app = firebase_admin.initialize_app(
                credentials.Certificate(service_account),
                {"projectId": project_id},
            )
        return firestore.client(app=app)
    except (FirebaseError, GoogleAPIError, GoogleAuthError, TypeError, ValueError) as error:
        logger.warning("Could not initialize Firestore: %s", error)
        return None


def read_firestore_cookies():
    client = get_firestore_client()
    if client is None:
        return None
    from firebase_admin.exceptions import FirebaseError
    from google.api_core.exceptions import GoogleAPIError

    try:
        snapshot = (
            client.collection(FIRESTORE_COLLECTION)
            .document(FIRESTORE_DOCUMENT)
            .get()
        )
        data = snapshot.to_dict() or {}
        cookies = data.get("cookies")
        if isinstance(cookies, str) and cookies.strip():
            return cookies
        logger.warning(
            "Firestore document %s/%s has no cookies value; trying a fallback.",
            FIRESTORE_COLLECTION,
            FIRESTORE_DOCUMENT,
        )
    except (FirebaseError, GoogleAPIError, ValueError) as error:
        logger.warning("Could not read cookies from Firestore: %s", error)
    return None


def write_firestore_cookies(text):
    client = get_firestore_client()
    if client is None:
        return False
    from firebase_admin.exceptions import FirebaseError
    from google.api_core.exceptions import GoogleAPIError

    try:
        (
            client.collection(FIRESTORE_COLLECTION)
            .document(FIRESTORE_DOCUMENT)
            .set({"cookies": text}, merge=True)
        )
        logger.info("Updated cookies in Firestore.")
        return True
    except (FirebaseError, GoogleAPIError, ValueError) as error:
        logger.warning("Could not write cookies to Firestore: %s", error)
        return False


def cookie_candidates():
    firestore_cookies = read_firestore_cookies()
    if firestore_cookies:
        yield "Firestore", firestore_cookies

    encoded = os.getenv("YT_COOKIES_B64")
    if encoded:
        try:
            yield "YT_COOKIES_B64", base64.b64decode(encoded, validate=True).decode()
        except (binascii.Error, UnicodeDecodeError):
            logger.warning("YT_COOKIES_B64 is invalid; trying another cookie source.")

    raw = os.getenv("YT_COOKIES")
    if raw and raw.strip():
        yield "YT_COOKIES", raw


def load_available_cookies(ctx, allow_empty=False):
    for source, text in cookie_candidates():
        try:
            cookies = parse_netscape(text)
            ctx.add_cookies(cookies)
            logger.info("Loaded YouTube cookies from %s.", source)
            return True
        except (PlaywrightError, ValueError, TypeError) as error:
            logger.warning("Ignoring cookies from %s: %s", source, error)

    if PROFILE.exists():
        logger.warning("No Firestore or environment cookies available; using the local browser profile.")
        return True
    if allow_empty:
        logger.warning("No saved cookies available; sign in in the browser to create a session.")
        return False
    sys.exit(
        "No cookies available. Configure Firestore, set YT_COOKIES/ YT_COOKIES_B64, "
        "or run: python refresh_cookies.py login"
    )


def read_cookies():
    with sync_playwright() as p:
        ctx = open_browser(p, headless=True)
        try:
            load_available_cookies(ctx)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://www.youtube.com", wait_until="domcontentloaded")
            page.wait_for_function("() => window.ytcfg", timeout=30_000)
            page.wait_for_timeout(5_000)   # let refreshed cookies arrive
            if not page.evaluate("() => window.ytcfg.get('LOGGED_IN')"):
                sys.exit("Signed out. Nothing uploaded. Run the login step again.")
            cookie_text = to_netscape(ctx.cookies())
            if not has_cookie_rows(cookie_text):
                sys.exit("No YouTube cookies found. Nothing uploaded.")
            write_firestore_cookies(cookie_text)
            return cookie_text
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
