"""Links that open a small part of Pretest to someone else.

    projects/.library/links/<id>.json   {id, kind, about, project, audience, made, on, ...}

    kind "vote"     real people see one version, or a question, and answer it. Nobody needs an account.
    kind "result"   anyone can read one result and, unless it is switched off, leave a comment.
    kind "join"     someone signs in and joins the project.

about is the test or study it opens, as "test/<slug>" or "study/<id>", or None for "join". The id is a
long random number, so only people who were given the link can open it. Switched off, it opens nothing.
"""

import re
import secrets
import threading
import time

import library
import llm
import project as proj

KINDS = ("vote", "result", "join")
MAX_COMMENTS = 500
changing = threading.RLock()  # two people can answer in the same moment


def _folder():
    path = proj.PROJECTS_DIR / ".library" / "links"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _save(link):
    proj.write_json(_folder() / f"{link['id']}.json", link)
    return link


def find(id_):
    """A link by its id, also when it is switched off. None if there is no such link."""
    return proj.read_json(_folder() / f"{id_}.json", None) if re.fullmatch(r"[0-9a-f]{24}", id_) else None


def live(id_, kind):
    """The link, if it is of this kind, switched on, and what it is about still exists."""
    link = find(id_)
    return link if link and link["kind"] == kind and link["on"] and library.project(link["project"]) and (kind == "join" or thing(link)) else None


def thing(link):
    """The folder of the test, or the study, a link is about. None once that is deleted."""
    what, _, id_ = link["about"].partition("/")
    if what == "study":
        return library.study(id_)
    path = proj.PROJECTS_DIR / id_
    return path if (path / "brief.json").exists() else None


def every(**fields):
    links = (proj.read_json(p, {}) for p in _folder().glob("*.json"))
    return sorted((x for x in links if all(x.get(k) == v for k, v in fields.items())), key=lambda x: x["made"])


def make(kind, project, about=None, audience=None):
    """There is one link of each kind for each thing. Asking again gives the same one, switched on."""
    with changing:
        known = next(iter(every(kind=kind, project=project, about=about, audience=audience)), None)
        fresh = {"id": secrets.token_hex(12), "kind": kind, "project": project, "about": about, "audience": audience, "made": time.time()}
        return _save((known or fresh) | {"on": True})


def change(id_, **fields):
    with changing:
        return _save(find(id_) | fields)


def comment(id_, name, words):
    with changing:
        link = find(id_)
        comments = link.get("comments", [])
        if len(comments) >= MAX_COMMENTS:
            raise ValueError("This page is full of comments.")
        return _save(link | {"comments": [*comments, {"id": secrets.token_hex(4), "name": name, "words": words, "at": time.time()}]})


def forget_comment(id_, comment_id):
    with changing:
        link = find(id_)
        return _save(link | {"comments": [c for c in link.get("comments", []) if c["id"] != comment_id]})


# ---------- Real answers ----------
def _money(study, i):
    from studies import money

    return money(study["prices"][i], study["currency"])


def ballot(link):
    """What someone who opens a vote link can be shown, and how many answers each has:
    [{"show": key, "words" or "picture", "ask", "choices", "answers": n}].
    """
    found = thing(link)
    if link["about"].startswith("study/"):
        real = found.get("real", {}).get(link["audience"])
        if found["kind"] == "price":
            ask = f"Would you {llm.ACTIONS[found['action']]}?"
            return [
                {"show": str(i), "words": f"{found['what']}\n{_money(found, i)}", "ask": ask, "choices": ["Yes", "No"], "answers": real[i][1] if real else 0}
                for i in range(len(found["prices"]))
            ]
        ask = "Which one would you click first?" if found["kind"] == "headline" else found["text"]
        return [{"show": "all", "ask": ask, "choices": found["choices"], "scale": found.get("scale", False), "answers": sum(real or [0])}]
    brief, counts = proj.read_json(found / "brief.json", {}), proj.read_json(found / "counts.json", {})
    ask = f"Would you {llm.ACTIONS[brief['action']]}?"
    return [
        {"show": o["name"], "ask": ask, "choices": ["Yes", "No"], "answers": counts.get(f"{link['audience']}|{o['name']}", [0, 0])[1]}
        | ({"words": o["words"]} if o["words"] else {"picture": o["name"], "label": o["label"]})
        for o in proj.options(found)
    ]


def hand_out(link):
    """Which version the next visitor sees: the one with the fewest answers, then the one shown least."""
    with changing:
        link = find(link["id"])
        shown = link.get("shown", {})
        cards = ballot(link)
        if not cards:
            return None
        low = min((c["answers"], shown.get(c["show"], 0)) for c in cards)
        card = secrets.choice([c for c in cards if (c["answers"], shown.get(c["show"], 0)) == low])
        change(link["id"], shown=shown | {card["show"]: shown.get(card["show"], 0) + 1})
        return card


def answer(link, show, choice, said=None):
    """Counts one real answer. choice is the place in the choices, said what the forecast was that day.
    Only counts are kept, never who answered. False if that version is gone."""
    with changing:
        card = next((c for c in ballot(link) if c["show"] == show), None)
        if not card or not 0 <= choice < len(card["choices"]):
            return False
        found = thing(link)
        if link["about"].startswith("study/"):
            real, audience = found.get("real", {}), link["audience"]
            if found["kind"] == "price":
                counts = real.get(audience) or [[0, 0] for _ in found["prices"]]
                yes, saw = counts[int(show)]
                counts[int(show)] = [yes + (choice == 0), saw + 1]
            else:
                counts = real.get(audience) or [0] * len(card["choices"])
                counts[choice] += 1
            library.save_study(found["id"], real=real | {audience: counts})
        else:
            yes, saw = proj.read_json(found / "counts.json", {}).get(f"{link['audience']}|{show}", [0, 0])
            proj.set_real(found, show, link["audience"], yes + (choice == 0), saw + 1, said)
        return True
