"""Hands out static/ and makes every page small, so the app feels instant.

The address of a file holds a fingerprint of the whole folder (/static/v-1a2b3c4d/app.js). A browser can
therefore keep a file for a year without asking again, and any change to any file gives all of them a new address.
"""

import gzip
import hashlib
from functools import lru_cache
from pathlib import Path

from flask import Response, abort, request, send_from_directory

FOLDER = Path(__file__).parent / "static"
KINDS = {".css": "text/css", ".js": "text/javascript", ".json": "application/json"}  # the ones that get smaller; fonts already are
SMALL = 1400  # bytes that fit in one network packet anyway


def version():
    """The fingerprint of static/ as it is now."""
    state = sorted((p.name, (s := p.stat()).st_mtime_ns, s.st_size) for p in FOLDER.iterdir() if p.is_file())
    return "v-" + hashlib.sha1(repr(state).encode()).hexdigest()[:10]


@lru_cache(maxsize=64)
def _packed(name, _when):
    return gzip.compress((FOLDER / name).read_bytes(), 9)


def _accepts_gzip():
    return request.accept_encodings["gzip"] > 0


def set_up(app):
    @app.get("/static/<path:name>", endpoint="static")
    def static(name):
        asked, _, rest = name.partition("/")
        name = rest if rest and asked.startswith("v-") else name
        path = FOLDER / name
        if Path(name).suffix in KINDS and "/" not in name and path.is_file() and _accepts_gzip():
            response = Response(_packed(name, path.stat().st_mtime_ns), mimetype=KINDS[path.suffix])
            response.headers["Content-Encoding"] = "gzip"
        elif "/" in name:
            abort(404)
        else:
            response = send_from_directory(FOLDER, name)
        response.headers["Vary"] = "Accept-Encoding"
        fresh = asked == version()  # an old address still answers, but nobody should keep what it says
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if fresh else "no-cache"
        return response

    @app.after_request
    def pack(response):
        if (
            response.mimetype in ("text/html", "application/json") and response.status_code == 200 and not response.direct_passthrough
            and "Content-Encoding" not in response.headers and _accepts_gzip() and len(response.get_data()) > SMALL
        ):
            response.set_data(gzip.compress(response.get_data(), 4))
            response.headers["Content-Encoding"] = "gzip"
            response.headers.add("Vary", "Accept-Encoding")
        return response

    @app.context_processor
    def address():
        return {"static": f"/static/{version()}"}
