"""How one person likes Pretest: looks, order and starting values. The first choice of each is the default.

Kept with their account, or in projects/.library/prefs.json where nobody has to sign in. What a whole team
should see the same way (colour, place, how sure before naming a winner) belongs to the project instead.
"""

import accounts
import project as proj

CHOICES = {
    "theme": {"light": "Light", "dark": "Dark", "system": "Like this computer"},
    "accent": {"ink": "Black", "blue": "Blue", "green": "Green", "orange": "Orange", "rose": "Rose"},
    "font": {"flex": "Google Sans", "system": "This computer’s"},
    "size": {"normal": "Normal", "small": "Small", "large": "Large"},
    "space": {"roomy": "Roomy", "tight": "Tight"},
    "corners": {"round": "Round", "soft": "Slight", "square": "Square"},
    "clothes": {"bright": "Bright", "soft": "Soft", "mono": "Black and white"},
    "motion": {"full": "They move", "still": "They stand still"},
    "home": {"rooms": "Pictures", "list": "List"},
    "order": {"recent": "Last changed", "name": "Name", "new": "Newest"},
    "numbers": {"show": "Show", "hide": "Hide"},
    "start": {"versions": "Compare versions", "headline": "Test headlines", "question": "Ask a question", "price": "Find a price"},
    "action": {"buy": "Buy it", "sign up": "Sign up", "click": "Click", "say yes": "Say yes"},
    "alerts": {"off": "Off", "on": "On"},
}
CURRENCY = "$"


def _file():
    return proj.PROJECTS_DIR / ".library" / "prefs.json"


def of(account):
    """Every setting of this person, chosen or default."""
    saved = (account.get("prefs") if account else proj.read_json(_file(), {})) or {}
    chosen = {key: saved[key] if saved.get(key) in options else next(iter(options)) for key, options in CHOICES.items()}
    return chosen | {"currency": saved.get("currency") or CURRENCY}


def save(account, sent):
    """Keeps the settings in sent that exist, and ignores the rest."""
    changes = {key: value for key, value in sent.items() if value in CHOICES.get(key, ())}
    if "currency" in sent:
        changes["currency"] = sent["currency"].strip()[:4]
    with accounts.changing:
        if account:
            now = accounts.account(account["id"]).get("prefs") or {}
            return of(accounts.change(account["id"], prefs=now | changes))
        path = _file()
        path.parent.mkdir(parents=True, exist_ok=True)
        proj.write_json(path, proj.read_json(path, {}) | changes)
        return of(None)
