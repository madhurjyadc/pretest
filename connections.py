"""Telling other tools that a result is in. The only file that sends anything to Slack, Discord or Zapier.

Someone who can edit a project pastes the address, so the server must not be talked into calling places it
can reach and they cannot. That is why only these hosts are allowed and a redirect is never followed.
"""

import logging
from urllib.parse import urlparse

import requests

TOOLS = {
    "hooks.slack.com": ("Slack", "/"), "discord.com": ("Discord", "/api/webhooks/"), "discordapp.com": ("Discord", "/api/webhooks/"),
    "hooks.zapier.com": ("Zapier", "/hooks/"),
}


def tool(address):
    """Slack, Discord or Zapier, or None when it is not an address of theirs."""
    try:
        where = urlparse(address)
        plain = where.scheme == "https" and where.netloc == where.hostname  # no port, no user name
    except ValueError:
        return None
    name, path = TOOLS.get(where.hostname, (None, "/"))
    return name if plain and where.path.startswith(path) else None


def _message(name, words, link):
    if name == "Slack":
        for sign, safe in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;")):
            words = words.replace(sign, safe)
        return {"text": f"{words}\n{link}"}
    if name == "Discord":
        return {"content": f"{words}\n{link}"[:1900], "allowed_mentions": {"parse": []}}
    return {"text": words, "link": link}


def tell(address, words, link):
    """Sends it. Raises ValueError with words for the user when it did not arrive."""
    name = tool(address)
    if not name:
        raise ValueError("That isn’t a Slack, Discord or Zapier webhook address.")
    try:
        answer = requests.post(address, json=_message(name, words, link), timeout=8, allow_redirects=False)
    except requests.RequestException:
        raise ValueError(f"{name} didn’t answer. Try again in a moment.") from None
    if not 200 <= answer.status_code < 300:
        raise ValueError(f"{name} didn’t accept it. Check that the address is complete and still active.")


def tell_quietly(address, words, link):
    """After a run. A message that does not arrive must never spoil the result."""
    try:
        tell(address, words, link)
    except ValueError as e:
        logging.getLogger(__name__).warning("message not sent: %s", e)
