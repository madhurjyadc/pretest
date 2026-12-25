"""Projects and audiences, and how a test uses them.

    projects/.library/projects/<id>.json    {id, name, about, owner, tint, place, learned}
    projects/.library/audiences/<id>.json   {id, project, name, audience, age_min, age_max, facts, people, seed}
    projects/.library/studies/<id>.json     questions and price searches, see studies.py

A test (a folder owned by project.py) names its project and its audiences in brief.json. When it
runs it copies each audience into its own crowds.json, so changing an audience later never
changes a finished result; the next run picks the changes up.
"""

import re
import shutil
import threading
import time
from pathlib import Path

import project as proj

CROWD = ("name", "audience", "age_min", "age_max", "facts", "people", "seed")
TINTS = ("sky", "butter", "sage", "rose", "apricot", "sea", "stone", "coral", "ocean", "lime")  # the ground behind a project's people, see app.css
# Where a project's people stand (drawn in static/places.js), and the words that suggest it.
PLACES = {
    "kitchen": "cook food meal recipe kitchen grocer snack restaurant eat diet dinner",
    "street": "car bike vehicle garage mechanic repair deliver scooter taxi driv shop",
    "metro": "commut news phone train travel headline read city",
    "home": "home famil parent kid rent sleep story stories tv",
    "cafe": "coffee cafe tea drink student",
    "office": "work team saas develop engineer freelanc invoice job software bank code",
    "park": "hike hiking outdoor run fitness dog walk garden weekend",
}
KNOWN_CROWDS = Path(__file__).parent / "known_crowds.json"
KNOWN_HEADLINES = Path(__file__).parent / "known_headlines.json"
SURE = (70, 80, 90)  # how many of 100 imagined launches a winner has to win, for each project to choose
ASKED = ("audience", "age_min", "age_max", "facts", "people")  # what makes an answer out of date


_changing = threading.Lock()


def folder(kind):
    path = proj.PROJECTS_DIR / ".library" / kind
    path.mkdir(parents=True, exist_ok=True)
    return path


def _all(kind):
    return sorted((proj.read_json(p, {}) for p in folder(kind).glob("*.json")), key=lambda x: x["made"])


def _get(kind, id_):
    path = folder(kind) / f"{proj.slugify(id_)}.json"
    return proj.read_json(path, None)


def _create(kind, name, /, **fields):
    base = id_ = proj.slugify(name)[:40].strip("-")
    number = 1
    while (folder(kind) / f"{id_}.json").exists():
        number += 1
        id_ = f"{base}-{number}"
    item = {"id": id_, "name": name, "made": time.time()} | fields
    proj.write_json(folder(kind) / f"{id_}.json", item)
    return item


def _save(kind, id_, changes):
    with _changing:  # two people, or a run and a person, can save the same thing at once
        item = _get(kind, id_) | changes
        proj.write_json(folder(kind) / f"{id_}.json", item)
    return item


def _trash(kind, id_):
    bin_ = proj.PROJECTS_DIR / ".trash"
    bin_.mkdir(exist_ok=True)
    (folder(kind) / f"{id_}.json").rename(bin_ / f"{kind}-{id_}-{int(time.time())}.json")


def projects():
    return _all("projects")


def project(id_):
    return _get("projects", id_)


def next_tint(among):
    used = [p.get("tint") for p in among]
    return min(TINTS, key=used.count)


def create_project(name, about="", owner=None, tint=None, place=None):
    """owner is the id of an account, or None where nobody has to sign in."""
    return _create(
        "projects", name, about=about, owner=owner, tint=tint or next_tint(projects()), learned=None,
        **({"place": place} if place in PLACES else {}),
    )


def adopt_unowned(owner):
    """Projects from before anyone signed in go to this account."""
    for project_ in projects():
        if not project_.get("owner"):
            save_project(project_["id"], owner=owner)


def place(project_):
    """The place someone picked, or the one its words and audiences suggest."""
    if project_.get("place") in PLACES:
        return project_["place"]
    said = " ".join([project_["name"], project_.get("about", "")] + [a["audience"] for a in audiences(project_["id"])])
    words = re.findall(r"[a-z]+", said.lower())
    fits = {name: sum(w.startswith(tuple(hints.split())) for w in words) for name, hints in PLACES.items()}
    best = max(fits, key=fits.get)
    return best if fits[best] else list(PLACES)[sum(map(ord, project_["id"])) % len(PLACES)]


def save_project(id_, **changes):
    return _save("projects", id_, changes)


def sure(id_):
    """How often a winner has to win before this project names it."""
    chosen = (project(id_) or {}).get("sure")
    return chosen if chosen in SURE else 80


def erase(owner):
    """Everything of an account that is leaving, for good, also what is in the trash. Shared projects of others stay."""
    bin_, theirs = proj.PROJECTS_DIR / ".trash", set()
    here = [(p, proj.read_json(p, {})) for p in folder("projects").glob("*.json")]
    gone = [(p, proj.read_json(p, {})) for p in bin_.glob("projects-*.json")]
    for path, item in here + gone:
        if item.get("owner") == owner:
            theirs.add(item["id"])
            path.unlink()
        elif owner in item.get("members", []):
            proj.write_json(path, item | {"members": [m for m in item["members"] if m != owner]})
    for path in [p for kind in ("audiences", "studies", "links") for p in folder(kind).glob("*.json")] + [*bin_.glob("audiences-*.json"), *bin_.glob("studies-*.json")]:
        if proj.read_json(path, {}).get("project") in theirs:
            path.unlink()
    for brief in [*proj.PROJECTS_DIR.glob("*/brief.json"), *bin_.glob("*/brief.json")]:
        if proj.read_json(brief, {}).get("project") in theirs:
            shutil.rmtree(brief.parent)


def empty_trash(days=30):
    """Online, what someone deleted does not stay for ever. Every name in the trash ends with the moment it got there."""
    for path in (proj.PROJECTS_DIR / ".trash").glob("*"):
        when = path.stem.rsplit("-", 1)[-1]
        if when.isdigit() and time.time() - int(when) > days * 86400:
            shutil.rmtree(path) if path.is_dir() else path.unlink()


def trash_project(id_):
    """The project with its audiences and tests. All of it stays on disk in projects/.trash."""
    for slug in tests(id_):
        proj.trash(proj.PROJECTS_DIR / slug)
    for study_ in studies(id_):
        trash_study(study_["id"])
    for audience_ in audiences(id_):
        _trash("audiences", audience_["id"])
    _trash("projects", id_)


def audiences(project_id):
    return [a for a in _all("audiences") if a["project"] == project_id]


def audience(id_):
    return _get("audiences", id_)


def create_audience(project_id, name, audience, age_min, age_max, facts="", people=(), seed=None):
    made = _create(
        "audiences", name, project=project_id, audience=audience, age_min=age_min, age_max=age_max,
        facts=facts, people=list(people), seed=seed,
    )
    return made if seed else save_audience(made["id"], seed=made["id"])


def save_audience(id_, **changes):
    return _save("audiences", id_, changes)


def trash_audience(id_):
    _trash("audiences", id_)


def tests(project_id):
    return [s for s in proj.list_projects() if proj.read_json(proj.PROJECTS_DIR / s / "brief.json", {}).get("project") == project_id]


def studies(project_id):
    return [s for s in _all("studies") if s["project"] == project_id]


def study(id_):
    return _get("studies", id_)


def create_study(project_id, name, **fields):
    return _create("studies", name, project=project_id, results={}, **fields)


def save_study(id_, **changes):
    return _save("studies", id_, changes)


def trash_study(id_):
    _trash("studies", id_)


def as_asked(audience_):
    """An audience the way a test or a study remembers it."""
    return {"id": audience_["id"]} | {key: audience_[key] for key in CROWD}


def crowds(test):
    """The audiences of a test as it last saw them. One that has not been asked yet is shown as it is now."""
    frozen = proj.read_json(test / "crowds.json", {})
    result = []
    for id_ in proj.read_json(test / "brief.json", {}).get("audiences", []):
        now, then = audience(id_), frozen.get(id_)
        if now or then:
            changed = bool(now and then) and any(now[key] != then[key] for key in ASKED)
            result.append((then or as_asked(now)) | {"changed": changed, "name": (now or then)["name"]})
    return result


def known_headlines():
    """Real past headline tests: [[[clicks per 1,000, headline], [clicks per 1,000, headline]]]."""
    return proj.read_json(KNOWN_HEADLINES, {})["tests"]


def known_crowds():
    """Real answers of real crowds that come with Pretest: {kind: {about, action, source, results}}."""
    return proj.read_json(KNOWN_CROWDS, {})


def everyday():
    """Nine ordinary products at a price, cheap and dear ones: what a tested thing stands next to.

    Their real answers are left out, so nothing about real crowds reaches the forecast.
    """
    things = [what for what, _ in known_crowds()["groceries"]["results"]]
    names = list(dict.fromkeys(what.rsplit(": $", 1)[0] for what in things))
    return [[what for what in things if what.startswith(f"{name}: $")][i % 4] for i, name in enumerate(names[:: len(names) // 9][:9])]


def freeze(test, past=(), alike=None):
    """Copy the audiences as they are now into the test, with the real results known so far.

    alike is {audience id: the kind in known_crowds() this test is an example of}.
    """
    frozen = proj.read_json(test / "crowds.json", {})
    for id_ in proj.read_json(test / "brief.json", {}).get("audiences", []):
        if now := audience(id_):
            kind = (alike or {}).get(id_)
            frozen[id_] = as_asked(now) | {"past": list(past)} | ({"alike": kind} if kind else {})
    proj.write_json(test / "crowds.json", frozen)


def real_results(project_id):
    """What really happened in this project: [{test, option, audience, action, what, in_100}]."""
    found = []
    for slug in tests(project_id):
        test = proj.PROJECTS_DIR / slug
        real, brief = proj.read_json(test / "real.json", {}), proj.read_json(test / "brief.json", {})
        for option in proj.options(test) if real else []:
            # "Picture 2" teaches nobody anything. A picture with a name of its own might.
            if option["words"] is None and option["label"].startswith("Picture "):
                continue
            for crowd in crowds(test):
                value = real.get(f"{crowd['id']}|{option['name']}")
                if value is not None:
                    found.append({
                        "test": slug, "option": option["name"], "audience": crowd["id"], "action": brief["action"],
                        "what": proj.one_line(option["label"], 160), "in_100": value,
                    })
    return found


def adopt_strays():
    """Tests from before projects existed get a project and an audience of their own, people included."""
    for slug in proj.list_projects():
        test = proj.PROJECTS_DIR / slug
        brief = proj.read_json(test / "brief.json", {})
        if "project" in brief or not proj.screenshots(test):  # nothing in it to keep
            continue
        home = create_project(brief["name"])
        ids = []
        if brief.get("audience"):
            people = proj.read_json(test / "personas.json", [])
            made_for = proj.read_json(test / "people_for.json", None)
            same = made_for in (None, [brief["audience"], brief["age_min"], brief["age_max"]])
            ids = [create_audience(
                home["id"], proj.short_name(brief["audience"]), brief["audience"], brief["age_min"], brief["age_max"],
                people=people if same else [], seed=slug,
            )["id"]]
        proj.write_json(test / "brief.json", brief | {"project": home["id"], "audiences": ids})
        if ids:
            freeze(test)
