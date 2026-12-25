"""Who is using Pretest: signing in with Google or GitHub, and the accounts behind it.

    projects/.library/accounts/<id>.json   {id, made, name, email, logins, key, prefs}

A provider is on when .env holds its CLIENT_ID and CLIENT_SECRET. With none on, there is no
sign-in at all and the app is open, which is only right on your own computer. Pretest never
sees a password; Google or GitHub only tells it who someone is.
"""

import hmac
import os
import secrets
import threading
import time

from authlib.integrations.flask_client import OAuth

import project as proj

PROVIDERS = {
    "google": {
        "server_metadata_url": "https://accounts.google.com/.well-known/openid-configuration",
        "client_kwargs": {"scope": "openid email profile", "code_challenge_method": "S256"},
    },
    "github": {
        "authorize_url": "https://github.com/login/oauth/authorize",
        "access_token_url": "https://github.com/login/oauth/access_token",
        "api_base_url": "https://api.github.com/",
        "client_kwargs": {"scope": "user:email", "code_challenge_method": "S256"},
    },
}
NAMES = {"google": "Google", "github": "GitHub"}
WHERE = {  # to get the keys, and what they call the callback address there
    "google": ("Make a “Web application” client at Google", "https://console.cloud.google.com/auth/clients", "Authorized redirect URIs"),
    "github": ("Register a new OAuth app at GitHub", "https://github.com/settings/applications/new", "Authorization callback URL"),
}
ready = []  # the providers that are on
oauth = OAuth()
changing = threading.RLock()  # two clicks can arrive in the same moment


def set_up(app):
    app.secret_key = _secret()
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=30 * 24 * 3600)
    oauth.init_app(app)
    for name, settings in PROVIDERS.items():
        id_, secret = (os.environ.get(f"{name.upper()}_CLIENT_{part}", "").strip() for part in ("ID", "SECRET"))
        if id_ and secret:
            oauth.register(name, client_id=id_, client_secret=secret, **settings)
            ready.append(name)


def _secret():
    """Signs the cookie that remembers someone. Kept on disk, so a restart signs nobody out."""
    if os.environ.get("PRETEST_SECRET"):
        return os.environ["PRETEST_SECRET"]
    path = proj.PROJECTS_DIR / ".library" / "secret"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
            file.write(secrets.token_hex(32))
    return path.read_text()


def who(provider, token):
    """{login, name, email} of whoever just signed in. email is None unless the provider has verified it."""
    if provider == "google":
        said = token["userinfo"]
        verified = said.get("email") if said.get("email_verified") is True else None
        return {"login": f"google:{said['sub']}", "name": said.get("name") or verified or "You", "email": verified}
    client = oauth.create_client("github")
    said, emails = (client.get(path, token=token) for path in ("user", "user/emails"))
    said.raise_for_status()
    emails.raise_for_status()
    said = said.json()
    verified = next((e["email"] for e in emails.json() if e["primary"] and e["verified"]), None)
    return {"login": f"github:{said['id']}", "name": said.get("name") or said["login"], "email": verified}


def _folder():
    path = proj.PROJECTS_DIR / ".library" / "accounts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def everyone():
    return sorted((proj.read_json(p, {}) for p in _folder().glob("*.json")), key=lambda a: a["made"])


def account(id_):
    return next((a for a in everyone() if a["id"] == id_), None)


def by_key(key):
    return next((a for a in everyone() if hmac.compare_digest(a["key"].encode(), key.encode())), None)


def welcome(person):
    """The account of someone who signed in, made on their first visit.

    Google and GitHub lead to the same account when both have verified the same email.
    """
    known = everyone()
    email = person["email"].lower() if person["email"] else None
    found = next((a for a in known if person["login"] in a["logins"]), None)
    found = found or next((a for a in known if email and a["email"] == email), None)
    found = found or {"id": secrets.token_hex(8), "made": time.time(), "name": person["name"], "email": email, "logins": [], "key": secrets.token_urlsafe(24)}
    if person["login"] not in found["logins"]:
        found = found | {"logins": [*found["logins"], person["login"]]}
        proj.write_json(_folder() / f"{found['id']}.json", found)
    return found


def is_first(account_):
    """The first person to sign in is the one who set Pretest up. Written down, so nobody moves up when they leave."""
    path = proj.PROJECTS_DIR / ".library" / "first.json"
    if not path.exists():
        proj.write_json(path, everyone()[0]["id"])
    return proj.read_json(path, None) == account_["id"]


def change(id_, **changes):
    with changing:
        changed = account(id_) | changes
        proj.write_json(_folder() / f"{id_}.json", changed)
    return changed


def new_key(id_):
    """A fresh key for code. The old one stops working at once."""
    return change(id_, key=secrets.token_urlsafe(24))


def remove(id_):
    (_folder() / f"{id_}.json").unlink(missing_ok=True)
    if not everyone():
        (proj.PROJECTS_DIR / ".library" / "first.json").unlink(missing_ok=True)
