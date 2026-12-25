"""What the paid AI costs, and the most anyone may spend in a month.

    projects/.library/spending/2026-12.json   {account id: {dollars, calls}}

Only used with an ANTHROPIC_API_KEY in .env. Without one the crowd runs on the owner's own Claude plan.
The limits stop new questions; answers already on their way still arrive, so a run can end slightly over.
"""

import os
import threading
import time

import project as proj

NOBODY = "local"
_lock = threading.Lock()


class OverLimit(Exception):
    """This month's money is spent. The words are for the user."""


def paid():
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def limits():
    """(dollars a month for one person, dollars a month for everyone together)."""
    return tuple(float(os.environ.get(name) or most) for name, most in (("PRETEST_LIMIT_PERSON", 5), ("PRETEST_LIMIT_TOTAL", 50)))


def _path():
    folder = proj.PROJECTS_DIR / ".library" / "spending"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{time.strftime('%Y-%m')}.json"


def this_month(who):
    """{"dollars", "calls"} of one person so far."""
    return proj.read_json(_path(), {}).get(who or NOBODY, {"dollars": 0, "calls": 0})


def check(who):
    """Raises OverLimit when this person, or everyone together, has spent the month's money."""
    each, everyone = limits()
    if this_month(who)["dollars"] >= each:
        raise OverLimit("You’ve used this month’s tests. They start again on the 1st. Every finished answer is saved.")
    if sum(x["dollars"] for x in proj.read_json(_path(), {}).values()) >= everyone:
        raise OverLimit("Pretest has reached its spending limit for this month. Every finished answer is saved.")


def note(who, dollars):
    with _lock:
        path = _path()
        known = proj.read_json(path, {})
        mine = known.get(who or NOBODY, {"dollars": 0, "calls": 0})
        proj.write_json(path, known | {who or NOBODY: {"dollars": mine["dollars"] + dollars, "calls": mine["calls"] + 1}})
