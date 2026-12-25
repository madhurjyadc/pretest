"""How often one person may do something. Kept in memory: a restart forgets it, and that is fine."""

import threading
import time
from collections import defaultdict, deque

_seen = defaultdict(deque)
_lock = threading.Lock()


def too_often(what, who, most, seconds):
    """Notes one more try, and says whether it is one too many."""
    now, key = time.monotonic(), (what, who)
    with _lock:
        if len(_seen) > 50_000:  # someone is making up addresses
            _seen.clear()
        tries = _seen[key]
        while tries and now - tries[0] > seconds:
            tries.popleft()
        if len(tries) >= most:
            return True
        tries.append(now)
        return False
