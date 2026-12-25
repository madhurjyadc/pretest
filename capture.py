"""A picture of a live web page, taken with the Chrome that is already on this computer."""

import shutil
import socket
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

CHROMES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "google-chrome", "chromium", "chromium-browser",
]


def is_link(text):
    return text.startswith(("http://", "https://")) and " " not in text


def page(link):
    """(file name, PNG bytes). Raises ValueError with words for the user when it can't be done."""
    link = link if "://" in link else f"https://{link}"
    where = urlparse(link)
    try:
        port = where.port or (443 if where.scheme == "https" else 80)
    except ValueError:
        port = None
    if where.scheme not in ("http", "https") or not where.hostname or not port:
        raise ValueError("That doesn't look like a web address.")
    try:  # Chrome would happily take a picture of its own error page
        socket.create_connection((where.hostname, port), 8).close()
    except OSError:
        raise ValueError("Nothing answered at that address. Check it, or add a screenshot instead.") from None
    chrome = next((c for c in CHROMES if shutil.which(c)), None)
    if not chrome:
        raise ValueError("Testing a link needs Google Chrome on this computer. A screenshot works too.")
    with tempfile.TemporaryDirectory() as folder:
        shot = Path(folder) / "page.png"
        try:
            subprocess.run(
                [chrome, "--headless=new", "--hide-scrollbars", "--window-size=1280,1400", "--virtual-time-budget=8000",
                 f"--user-data-dir={folder}/profile", "--no-first-run", f"--screenshot={shot}", link],
                check=False, capture_output=True, timeout=40,
            )
        except subprocess.TimeoutExpired:
            pass
        if not shot.exists():
            raise ValueError("That page didn't load. Check the address, or add a screenshot instead.")
        return f"{where.hostname.removeprefix('www.')}{where.path.rstrip('/')}".replace("/", " ") + ".png", shot.read_bytes()
