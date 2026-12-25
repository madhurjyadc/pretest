"""What changes when Pretest is on the internet instead of on one computer.

Set PRETEST_URL to the public address (https://...) and all of this is on: secure cookies, trust in the
one proxy in front, and no pictures of links, because a server could be sent to places only it can reach.
The checks on where a request comes from, and the headers, are always on.
"""

import os
import secrets
from urllib.parse import urlparse

from flask import abort, g, request
from werkzeug.middleware.proxy_fix import ProxyFix

HEADERS = {
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin", "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
POLICY = (
    "default-src 'self'; script-src 'self' 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


def address():
    """The public address without a slash at the end, or None on your own computer."""
    return os.environ.get("PRETEST_URL", "").strip().rstrip("/") or None


def set_up(app):
    online = address()
    if online:
        if not online.startswith("https://"):
            raise SystemExit("PRETEST_URL has to start with https://")
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
        app.config.update(SESSION_COOKIE_SECURE=True, PREFERRED_URL_SCHEME="https")

    @app.before_request
    def only_from_our_own_pages():
        """Another website must not be able to press buttons here in a visitor's name."""
        g.nonce = secrets.token_urlsafe(16)
        came_from = request.headers.get("Origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and came_from and urlparse(came_from).netloc != request.host:
            abort(403)

    @app.after_request
    def headers(response):
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        if response.mimetype == "text/html":
            response.headers["Content-Security-Policy"] = POLICY.format(nonce=g.get("nonce", ""))
            response.headers["Cache-Control"] = "no-store"
        if online:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    app.jinja_env.globals["nonce"] = lambda: g.get("nonce", "")
    app.jinja_env.globals["online"] = bool(online)
