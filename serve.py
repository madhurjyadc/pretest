"""Pretest for real use: a proper web server, one process. Run: .venv/bin/python serve.py

One process only: which tests are running is kept in memory. PORT and HOST can be set from outside.
"""

import os

from waitress import serve

import app as web
import hosting

if __name__ == "__main__":
    if hosting.address() and not web.accounts.ready:
        raise SystemExit("PRETEST_URL is set, but sign-in is not. Anyone could open Pretest. Add the Google or GitHub keys first.")
    web.library.adopt_strays()
    web.pick_up()
    if hosting.address():
        web.library.empty_trash()
    host = os.environ.get("HOST", "0.0.0.0" if hosting.address() else "127.0.0.1")
    serve(
        web.app, host=host, port=int(os.environ.get("PORT", "5050")), threads=16, max_request_body_size=41 * 1024 * 1024,
        clear_untrusted_proxy_headers=not hosting.address(),  # online, hosting.py reads who and what the proxy says
    )
