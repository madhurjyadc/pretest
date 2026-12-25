"""Pretest web app. Run: .venv/bin/python app.py, then open http://127.0.0.1:5050"""

import io
import json
import os
import re
import tempfile
import threading
import time
import zipfile
from datetime import date

import requests
from authlib.integrations.flask_client import OAuthError
from flask import (
    Flask,
    abort,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    session,
    url_for,
)
from PIL import Image
from werkzeug.utils import secure_filename

import accounts
import capture
import connections
import files
import hosting
import library
import limits
import links
import llm
import odds
import outside
import prefs
import prices
import project as proj
import report
import run_experiment as exp
import sheets
import spending
import studies

app = Flask(__name__, static_folder=None)  # files.py hands out static/
app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024
app.jinja_env.globals["TINTS"] = library.TINTS
accounts.set_up(app)
files.set_up(app)
hosting.set_up(app)
app.jinja_env.globals["PLACES"] = library.PLACES
app.jinja_env.globals["ACTIONS"] = list(llm.ACTIONS)
app.jinja_env.globals["SCALES"] = studies.SCALES
KEPT = "This can’t be undone." if hosting.address() else "A copy stays on this computer, in projects/.trash."
app.jinja_env.globals["kept"] = KEPT
app.jinja_env.filters |= report.FILTERS
app.register_blueprint(outside.pages)
going = threading.Lock()
runs = {}  # {test or study: {state, done, total, error, who}}
AT_ONCE = 3  # runs one person can have going

UNTITLED = "Untitled test"
NOBODY = {"id": None, "name": "", "audience": "", "people": []}  # a test without an audience yet
EXAMPLES = {
    "prices": {
        "title": "Two prices", "project": "Meal kit", "about": "A weekly box of ingredients and recipes", "name": "Price per serving",
        "words": ["A weekly meal kit. $5.99 a serving.", "A weekly meal kit. $7.99 a serving, free delivery."],
        "crowd": "Home cooks", "audience": "People in the US who cook dinner at home most days", "action": "sign up",
    },
    "headlines": {
        "title": "Two headlines", "project": "Code review tool", "about": "Finds bugs in pull requests", "name": "Homepage headline",
        "words": ["Ship faster with AI code review", "Catch bugs before your teammates do"],
        "crowd": "Startup engineers", "audience": "Software engineers at startups who review pull requests every day", "action": "click",
    },
    "names": {
        "title": "Two names", "project": "A new bank", "about": "A bank account for people starting their first job", "name": "What to call it",
        "words": ["A bank called Pickle", "A bank called Northline"],
        "crowd": "First jobbers", "audience": "People who started their first full-time job in the last year", "action": "sign up",
    },
}


class Stopped(Exception):
    """The user pressed Stop."""


def sent():
    """The fields of a form, or of the JSON that code sent."""
    return g.get("fields") or request.form


def text(field, most=400):
    return " ".join(sent().get(field, "").split())[:most]


def ages():
    try:
        return sorted(min(max(int(request.form[key]), 16), 90) for key in ("age_min", "age_max"))
    except (KeyError, ValueError):
        abort(400, "Ages need to be whole numbers.")


@app.template_filter("day")
def day(when):
    """A moment as people say it: Today, Yesterday, 12 Dec."""
    on = date.fromtimestamp(when)
    ago = (date.today() - on).days
    return {0: "Today", 1: "Yesterday"}.get(ago) or f"{on.day} {on:%b}" + ("" if on.year == date.today().year else f" {on.year}")


@app.template_filter("ago")
def ago(when):
    """The same for something recent: Just now, 5 min ago, 3 h ago, then the day."""
    minutes = (time.time() - when) / 60
    if minutes < 60:
        return "Just now" if minutes < 2 else f"{minutes:.0f} min ago"
    return f"{minutes / 60:.0f} h ago" if minutes < 12 * 60 else day(when)


# ---------- Who is asking ----------
SIGNED_OUT = {"static", "sign_in", "log_in", "logged_in", "health"}  # everything else needs an account


@app.before_request
def know_who():
    """g.account is whoever is signed in, or None. Without a sign-in provider the app is open to its one user."""
    g.account = None
    g.prefs = prefs.of(None)
    if not accounts.ready:
        return None
    key = request.headers.get("Authorization", "").removeprefix("Bearer ").strip() if request.path.startswith("/api/") else ""
    g.account = accounts.by_key(key) if key else accounts.account(session.get("account"))
    g.prefs = prefs.of(g.account)
    if g.account or request.endpoint in SIGNED_OUT or request.blueprint == "outside":
        return None
    if "text/html" in request.headers.get("Accept", "") and not request.path.startswith("/api/"):
        return redirect(url_for("sign_in", next=request.full_path.rstrip("?") if request.method == "GET" else "/"), 303)
    return jsonify(error="You’re signed out. Reload the page to sign in again."), 401


def me():
    return g.account["id"] if g.get("account") else None


def mine(project):
    """Theirs to work in: they own it, or its owner invited them."""
    return bool(project) and (not accounts.ready or (me() is not None and me() in [project.get("owner"), *project.get("members", [])]))


def owned(id_):
    """A project of theirs that they may also delete and share. A member is told why not."""
    project = a_project(id_)
    if accounts.ready and project.get("owner") != me():
        abort(400, "Only the person who made this project can do that.")
    return project


def my_projects():
    return [p for p in library.projects() if mine(p)]


def a_project(id_):
    """A project of whoever is asking. Someone else's does not exist as far as they can tell."""
    project = library.project(id_)
    return project if mine(project) else abort(404)


def new_project_for_me(name, about="", place=None):
    return library.create_project(name, about, owner=me(), tint=library.next_tint(my_projects()), place=place)


def project_dir(slug):
    """The folder of one of their tests. Every page about a test comes through here."""
    path = proj.PROJECTS_DIR / secure_filename(slug)
    a_project(proj.read_json(path / "brief.json", {}).get("project") or abort(404))
    return path


def is_running(slug):
    return runs.get(slug, {}).get("state") == "running"


def editable(slug):
    """The project folder, unless a run is reading it right now."""
    path = project_dir(slug)
    if is_running(slug):
        abort(400, "The crowd is answering. Stop the run to make changes.")
    return path


def option_path(path, name, folder="samples"):
    img = path / folder / secure_filename(name)
    if not img.is_file():
        abort(404)
    return img


def spender():
    """Whose question it is, once they may ask one. Without a paid key the crowd runs on the owner's own plan, so only for them."""
    if spending.paid():
        try:
            spending.check(me())
        except spending.OverLimit as e:
            abort(400, str(e))
    elif accounts.ready and not accounts.is_first(g.account):
        abort(400, "This Pretest runs on its owner’s personal AI plan, so only they can ask the crowd. You can still set things up and read results.")
    return me()


def begin(key, job):
    """Starts job(progress, who) in the background, for whoever is asking."""
    who = spender()
    if sum(r["state"] == "running" and r.get("who") == who for r in list(runs.values())) >= AT_ONCE:
        abort(400, f"{AT_ONCE} of your tests are still running. Wait for one to finish.")
    runs[key] = {"state": "running", "done": 0, "total": 0, "who": who}
    remember_runs()
    threading.Thread(target=work, args=(key, job, who, hosting.address() or request.host_url.rstrip("/")), daemon=True).start()


def start(slug):
    path = project_dir(slug)
    begin(slug, lambda progress, who: exp.run(path, exp.make_asker(who), exp.make_forecaster(who), progress))


def work(key, job, who, site):
    """Runs job and keeps runs[key] telling how it goes. Afterwards it tells whoever wants to know."""
    status = runs[key]

    def progress(done, total):
        if status.get("stop"):
            raise Stopped
        status.update(done=done, total=total)

    try:
        job(progress, who)
        status["state"] = "done"
    except Stopped:
        status["state"] = "idle"
    except spending.OverLimit as e:
        status.update(state="error", error=str(e))
    except llm.QuotaExhausted as e:
        status.update(state="error", error=f"Your AI plan's limit is reached ({e}). Every finished answer is saved.")
    except ValueError:
        app.logger.exception("an answer could not be read")
        status.update(state="error", error="One answer came back garbled. Every finished answer is saved, so just carry on.")
    except Exception as e:
        app.logger.exception("run stopped")
        status.update(state="error", error=f"The crowd stopped answering: {e}. Every finished answer is saved.")
    remember_runs()
    if status["state"] == "done":
        try:
            finished(key, who, site)
        except Exception:  # the result is safe; only what follows from it went wrong
            app.logger.exception("after the run")


def finished(key, who, site):
    """What a new result sets off: the project learns from it, and Slack or Discord hears about it."""
    if key.startswith("study "):
        study = library.study(key.removeprefix("study "))
        home_, name, words, page = study["project"], study["name"], studies.view(study)["headline"], f"/s/{study['id']}"
    else:
        seen = overview(key)
        home_, name, page = proj.read_json(proj.PROJECTS_DIR / key / "brief.json", {})["project"], seen["name"], seen["url"]
        words = f"Go with “{report.short(seen['winner'], 80)}”" if seen["winner"] else seen["text"]
        learn(home_, who)
    if address := (library.project(home_) or {}).get("news"):
        connections.tell_quietly(address, f"{name}: {words}", site + page)


def _going():
    return proj.PROJECTS_DIR / ".library" / "running.json"


def remember_runs():
    """Which runs are going, on disk, so a restart can say that it cut them off."""
    _going().parent.mkdir(parents=True, exist_ok=True)
    with going:
        proj.write_json(_going(), [key for key, r in list(runs.items()) if r["state"] == "running"])


def pick_up():
    """After a restart: a run that was cut off says so, and carries on from its saved answers when someone presses Run."""
    for key in proj.read_json(_going(), []):
        runs.setdefault(key, {"state": "error", "done": 0, "total": 0, "error": "Pretest was restarted halfway. Every finished answer is saved, so just carry on."})
    remember_runs()


def learn(project_id, who=None):
    """Look for what the finished tests of a project have in common. Never gets in the way of a result."""
    finished = {slug: digest for slug in library.tests(project_id) if (digest := report.digest(slug))}
    known = library.project(project_id).get("learned") or {}
    seen = proj.short_hash("\n".join(finished.values()).encode())
    if len(finished) < 2 or known.get("seen") == seen:
        return
    try:
        points = llm.lessons(exp.make_asker(who), list(finished.values()))
    except Exception:
        app.logger.exception("could not sum up the project")
        return
    slugs = list(finished)
    library.save_project(project_id, learned={
        "seen": seen, "points": [{"point": p["point"], "tests": [slugs[n - 1] for n in p["tests"]]} for p in points],
    })


def options_of(slug, crowd):
    path = proj.PROJECTS_DIR / slug
    options = []
    for row in sorted(report.summarize(path, crowd), key=lambda r: r["name"]):
        img = path / "samples" / row["name"]
        with Image.open(img) as picture:
            width, height = picture.size
        voices = [{k: v[k] for k in ("text", "stance", "chat")} | {"person": v["persona"]["id"]} for v in row["voices"]]
        options.append(row | {
            "voices": voices, "width": width, "height": height,
            "src": f"/p/{slug}/img/{row['name']}?v={img.stat().st_mtime_ns}",
        })
    return options


def imagined(options):
    """Ten launches that could really happen, for the crowd to act out: [{option: in 100}]."""
    known = [o for o in options if o["in_100"] is not None]
    rows = odds.launches([o["in_100"] / 100 for o in known], count=10, seed=1) if len(known) > 1 else []
    return [{o["name"]: round(100 * share) for o, share in zip(known, row, strict=True)} for row in rows]


def state(slug):
    """Everything a test shows. Options are in the order they were added, once for each audience."""
    path = project_dir(slug)
    brief = proj.read_json(path / "brief.json", {})
    crowds, sure = [], library.sure(brief["project"])
    for crowd in library.crowds(path) or [{}]:
        options = options_of(slug, crowd)
        rows = sorted(options, key=lambda r: -1 if r["in_100"] is None else r["in_100"], reverse=True)
        crowds.append(NOBODY | {k: v for k, v in crowd.items() if k != "past"} | {
            "options": options, "verdict": report.verdict(rows, sure), "leader": rows[0]["name"] if rows else None,
            "learned_from": len(crowd.get("past", [])), "launches": imagined(options), "check": report.real_check(options),
        })
    return {
        "slug": slug,
        "brief": {"situation": ""} | {k: brief[k] for k in ("name", "action", "situation", "audiences") if k in brief},
        "project": {k: library.project(brief["project"])[k] for k in ("id", "name")},
        "audiences": [
            {k: a[k] for k in ("id", "name", "audience", "age_min", "age_max")} | {"people": len(a["people"])}
            for a in library.audiences(brief["project"])
        ],
        "crowds": crowds,
        "run": {"state": "idle"} | {k: v for k, v in runs.get(slug, {}).items() if k not in ("stop", "who")},
        "room": proj.MAX_OPTIONS - len(crowds[0]["options"]),
        "links": links_about(f"test/{slug}"),
    }


def is_blank(slug):
    path = proj.PROJECTS_DIR / slug
    return not proj.screenshots(path) and proj.read_json(path / "brief.json", {})["name"] == UNTITLED


_seen = {}


def remembered(name, state, work):
    """What work() said last time, as long as state (files with their times, settings) is the same. Read it, do not change it."""
    known = _seen.get(name)
    if not known or known[0] != state:
        if len(_seen) > 5000:
            _seen.clear()
        known = _seen[name] = (state, work())
    return known[1]


def _times(folder):
    return sorted((e.name, e.stat().st_mtime_ns) for e in os.scandir(folder)) if folder.exists() else []


def overview(slug):
    """One test in a few words, for lists. Worked out again only when something in it changed."""
    path = proj.PROJECTS_DIR / slug
    around = [_times(library.folder(kind)) for kind in ("audiences", "projects")]
    return remembered(str(path), (_times(path), _times(path / "samples"), is_running(slug), around), lambda: _overview(slug, path))


def _overview(slug, path):
    brief, crowds = proj.read_json(path / "brief.json", {}), library.crowds(path)
    found = [(crowd, report.summarize(path, crowd)) for crowd in crowds]
    known = [(crowd, rows, call) for crowd, rows in found if (call := report.verdict(rows, library.sure(brief["project"])))]
    test = {
        "slug": slug, "url": f"/p/{slug}", "name": brief["name"], "action": brief["action"], "options": len(proj.screenshots(path)), "top": None, "next": None,
        "versions": [{"label": o["label"], "in_100": None} for o in proj.options(path)],
        "running": is_running(slug), "changed": max(p.stat().st_mtime for p in path.iterdir()), "waiting": False, "winner": None, "seed": slug,
    }
    if test["running"]:
        return test | {"text": "Running now"}
    if not known:
        return test | {"text": "Not run yet"}
    crowd, rows, call = known[0]
    best = rows[0]
    winners = {rows[0]["name"] for _, rows, call in known if call["kind"] == "clear"}
    text_ = {"one": "One option", "close": "Too close to call"}.get(call["kind"], f"Clear winner, {call['lead']} ahead")
    if len(known) > 1 and len(winners) > 1:
        text_ = "Audiences disagree"
    return test | {
        "text": text_, "top": best["in_100"], "versions": [{"label": r["label"], "in_100": r["in_100"]} for r in rows], "seed": crowd["seed"],
        "winner": best["label"] if call["kind"] == "clear" else None,
        "next": best["why"]["next"] if best["why"] else None,
        "waiting": all(r["real"] is None for r in rows),
        "stances": {v["persona"]["id"]: {"text": v["text"], "stance": v["stance"]} for v in best["voices"]},
        "asked": crowd["id"], "about": best["label"],
    }


def overviews(project_id):
    tests = [overview(s) for s in library.tests(project_id) if not is_blank(s)]
    return sorted(tests, key=lambda t: -t["changed"])


def study_overview(study):
    """A question or a price search, in the same few words as a test, so every list can show both."""
    running = is_running(study_key(study["id"]))
    return remembered(("study", str(proj.PROJECTS_DIR), study["id"]), (study, running), lambda: _study_overview(study, running))


def _study_overview(study, running):
    now = studies.view(study)
    first = now["crowds"][0] if now["crowds"] else None
    labels = [studies.money(p, study["currency"]) for p in study["prices"]] if study["kind"] == "price" else study["choices"]
    shares = first["in_100"] if first else [None] * len(labels)
    versions = [{"label": label, "in_100": n} for label, n in zip(labels, shares, strict=True)]
    if first and study["kind"] == "price":  # what counts is the money, so the best earner stands first
        versions = [versions[i] for i in sorted(range(len(labels)), key=lambda i: -first["earn"][i])]
    if first and study["kind"] != "price" and not study.get("scale"):
        versions.sort(key=lambda v: -v["in_100"])
    badge = None
    if first:
        badge = studies.money(first["price"], study["currency"]) if study["kind"] == "price" else first.get("mean", max(shares))
    return {
        "slug": study["id"], "url": f"/s/{study['id']}", "name": study["name"], "text": "Running now" if running else now["headline"] or "Not run yet",
        "top": None if not first else first["share"] if study["kind"] == "price" else first.get("high", max(shares)), "badge": badge, "versions": versions,
        "running": running, "changed": max([study["made"], *(r["at"] for r in study["results"].values())]), "waiting": False, "winner": None, "next": None,
        "seed": study["id"], "options": len(labels), "kind": study["kind"],
    }


def everyone(project_id, tests):
    """The people of a project's audiences, each with the last thing they said."""
    groups = []
    for audience in library.audiences(project_id):
        last = next((t for t in tests if t.get("asked") == audience["id"]), None)
        people = []
        for p in audience["people"]:
            said = last["stances"].get(p["id"]) if last else None
            people.append({k: p[k] for k in ("id", "name", "age", "occupation")} | {
                "face": p.get("face"), "look": f"{p['budget_note']} {p['traits']}", "said": said["text"] if said else None, "stance": said["stance"] if said else None,
            })
        groups.append({
            "id": audience["id"], "name": audience["name"], "audience": audience["audience"], "seed": audience["seed"], "people": people,
            "ages": [audience["age_min"], audience["age_max"]], "facts": bool(audience["facts"]), "about": last["about"] if last else None, "test": last["slug"] if last else None,
        })
    return groups


def one_project(id_):
    """A project with its tests and people. Several parts of one page need it, so it is made once for each page."""
    made = g.setdefault("made", {})
    if id_ not in made:
        made[id_] = _one_project(a_project(id_))
    return made[id_]


def _one_project(project):
    id_ = project["id"]
    tests = overviews(id_)
    groups = everyone(id_, tests)
    tests = sorted(tests + [study_overview(s) for s in library.studies(id_)], key=lambda t: -t["changed"])
    return project | {"place": library.place(project), "tests": tests, "groups": groups, "changed": max([t["changed"] for t in tests] or [project["made"]])}


def all_projects():
    return sorted((one_project(p["id"]) for p in my_projects()), key=lambda p: -p["changed"])


@app.context_processor
def sidebar():
    projects, mine_ = all_projects(), g.get("prefs") or prefs.of(None)
    if mine_["order"] != "recent":
        projects.sort(key=(lambda p: p["name"].lower()) if mine_["order"] == "name" else (lambda p: -p["made"]))
    names = [[p["name"], url_for("show_project", id_=p["id"]), "Project"] for p in projects]
    names += [[t["name"], t["url"], p["name"], " ".join(v["label"] for v in t["versions"])] for p in projects for t in p["tests"]]
    names += [[g["name"], f"/a/{g['id']}", "Audience"] for p in projects for g in p["groups"]]
    return {"projects": projects, "names": names, "account": g.get("account"), "sign_in_on": bool(accounts.ready), "next_tint": library.next_tint(projects), "prefs": mine_}


@app.get("/health")
def health():
    """For the hosting service: it answers as long as Pretest can write its data."""
    proj.write_json(proj.PROJECTS_DIR / ".health.json", time.time())
    return jsonify(ok=True)


@app.get("/running")
def running():
    """The runs of whoever is asking, so any page can say when one is done."""
    found = []
    for key, r in list(runs.items()):
        if key.startswith("study "):
            it = library.study(key.removeprefix("study "))
            row = it and (it["project"], f"/s/{it['id']}", it["name"])
        else:
            it = proj.read_json(proj.PROJECTS_DIR / key / "brief.json", None)
            row = it and (it["project"], f"/p/{key}", it["name"])
        if row and mine(library.project(row[0])):
            found.append({"url": row[1], "name": row[2], "state": r["state"]})
    return jsonify(found)


@app.errorhandler(403)
def not_from_here(_):
    return jsonify(error="That came from another website, so nothing was changed."), 403


@app.errorhandler(400)
def bad_request(e):
    return jsonify(error=e.description), 400


@app.errorhandler(413)
def too_big(_):
    return jsonify(error="That picture is too big. Keep it under 40 MB."), 413


# ---------- Signing in ----------
def inside(address):
    """Only ever send people on to a page of this app."""
    return address if address and address.startswith("/") and not address.startswith("//") and "\\" not in address else "/"


@app.get("/sign-in")
def sign_in():
    if g.account:
        return redirect(inside(request.args.get("next")))
    return render_template(
        "sign_in.html", providers=[(name, accounts.NAMES[name]) for name in accounts.ready], problem="problem" in request.args,
        to_set_up=[(name, accounts.NAMES[name], *where) for name, where in accounts.WHERE.items()], back=hosting.address() or f"http://127.0.0.1:{request.host.partition(':')[2] or 5050}",
        next=inside(request.args.get("next")),
    )


@app.get("/sign-in/<provider>")
def log_in(provider):
    if provider not in accounts.ready:
        abort(404)
    if request.host.startswith("localhost"):  # the providers only know the address with numbers
        return redirect(request.url.replace("localhost", "127.0.0.1", 1))
    session["next"] = inside(request.args.get("next"))
    return accounts.oauth.create_client(provider).authorize_redirect(url_for("logged_in", provider=provider, _external=True))


@app.get("/sign-in/<provider>/done")
def logged_in(provider):
    """Google or GitHub sends people back here. Authlib checks that this browser is the one that left."""
    if provider not in accounts.ready:
        abort(404)
    try:
        person = accounts.who(provider, accounts.oauth.create_client(provider).authorize_access_token())
    except (OAuthError, requests.RequestException, KeyError, ValueError):
        app.logger.exception("sign-in did not work")
        return redirect(url_for("sign_in", problem=1))
    account, on_to = accounts.welcome(person), session.get("next")
    if accounts.is_first(account):
        library.adopt_unowned(account["id"])
    session.clear()
    session.permanent = True
    session["account"] = account["id"]
    return redirect(inside(on_to))


@app.post("/sign-out")
def sign_out():
    session.clear()
    return redirect(url_for("sign_in"), 303)


# ---------- Projects ----------
@app.get("/")
def home():
    tests = sorted((t | {"project": p} for p in all_projects() for t in p["tests"]), key=lambda t: -t["changed"])
    return render_template("home.html", examples=EXAMPLES, tests=tests[:8])


@app.post("/projects")
def new_project():
    name = text("name", 80)
    if not name:
        abort(400, "Give the project a name.")
    return redirect(url_for("show_project", id_=new_project_for_me(name, text("about", 200), request.form.get("place"))["id"]), 303)


@app.post("/examples/<key>")
def open_example(key):
    """A new project with everything filled in, ready to run."""
    example = EXAMPLES.get(key) or abort(404)
    project = new_project_for_me(example["project"], example["about"])
    audience = library.create_audience(project["id"], example["crowd"], example["audience"], 18, 65)
    path = create_test(project["id"], name=example["name"], action=example["action"], audiences=[audience["id"]])
    for words in example["words"]:
        proj.add_words(path, words)
    return redirect(f"/p/{path.name}", 303)


@app.get("/project/<id_>")
def show_project(id_):
    project = one_project(id_)
    invited = next((link_view(x) for x in links.every(kind="join", project=id_) if x["on"]), None)
    return render_template("project.html", project=project, like=like_last(id_), team=team(project), invited=invited, me=me())


@app.get("/project/<id_>/settings")
def project_settings(id_):
    project = one_project(id_)
    return render_template(
        "settings.html", project=project, team=team(project), me=me(), sure=library.sure(id_), levels=library.SURE,
        tool=connections.tool(project.get("news") or ""), site=hosting.address() or request.host_url.rstrip("/"),
    )


@app.post("/project/<id_>")
def edit_project(id_):
    """Saves whichever fields are sent."""
    a_project(id_)
    form, changes = request.form, {}
    if "name" in form:
        changes["name"] = text("name", 80) or abort(400, "Give the project a name.")
    if "about" in form:
        changes["about"] = text("about", 200)
    changes |= {k: form[k] for k, known in (("tint", library.TINTS), ("place", library.PLACES)) if form.get(k) in known}
    if form.get("sure", "").isdigit() and int(form["sure"]) in library.SURE:
        changes["sure"] = int(form["sure"])
    if "brand" in form:
        changes["brand"] = {"name": text("brand", 60), "hide": form.get("hide") == "1"}
    if "news" in form:
        changes["news"] = form["news"].strip()[:500]
        if changes["news"] and not connections.tool(changes["news"]):
            abort(400, "That isn’t a webhook address from Slack, Discord or Zapier.")
    return jsonify({k: v for k, v in library.save_project(id_, **changes).items() if k in ("id", "name", "about", "tint", "place", "sure", "brand")})


@app.post("/project/<id_>/news/try")
def try_news(id_):
    project = a_project(id_)
    if limits.too_often("news", me(), 10, 600):
        abort(400, "That’s a lot of tries. Wait a few minutes.")
    try:
        connections.tell(project.get("news") or "", f"Pretest is connected. Results of {project['name']} will show up here.", (hosting.address() or request.host_url.rstrip("/")) + f"/project/{id_}")
    except ValueError as e:
        abort(400, str(e))
    return jsonify(ok=True)


@app.post("/project/<id_>/delete")
def delete_project(id_):
    owned(id_)
    if any(is_running(s) for s in library.tests(id_)):
        abort(400, "A test in this project is still running. Stop it first.")
    library.trash_project(id_)
    return redirect("/", 303)


# ---------- Audiences ----------
def an_audience(id_):
    audience = library.audience(id_) or abort(404)
    a_project(audience["project"])
    return audience


def audience_fields():
    who = text("audience")
    if not who:
        abort(400, "Say who they are first.")
    low, high = ages()
    facts = request.form.get("facts", "").strip()[:4000]
    return {"name": text("name", 60) or proj.short_name(who), "audience": who, "age_min": low, "age_max": high, "facts": facts}


@app.post("/project/<id_>/audiences")
def new_audience(id_):
    a_project(id_)
    return jsonify(library.create_audience(id_, **audience_fields()))


@app.get("/a/<id_>")
def show_audience(id_):
    audience = an_audience(id_)
    return render_template("audience.html", audience=audience, project=one_project(audience["project"]))


@app.post("/a/<id_>")
def edit_audience(id_):
    an_audience(id_)
    return jsonify(library.save_audience(id_, **audience_fields()))


@app.post("/a/<id_>/people")
@app.post("/a/<id_>/people/<person>")
def meet_people(id_, person=None):
    """Ten new people, or one new person in someone's place."""
    audience = an_audience(id_)
    if person and not any(p["id"] == person for p in audience["people"]):
        abort(404)
    asker = exp.make_asker(spender())
    try:
        return jsonify(exp.swap_person(id_, person, asker) if person else exp.make_people(id_, asker))
    except Exception as e:
        app.logger.exception("no people")
        return jsonify(error=f"Nobody came back: {report.short(str(e), 120)}. Please try again."), 502


@app.post("/a/<id_>/people/<person>/edit")
def edit_person(id_, person):
    """Someone described by hand. Tests that are finished keep the person they asked."""
    audience = an_audience(id_)
    if not any(p["id"] == person for p in audience["people"]):
        abort(404)
    said = {k: text(k, most) for k, most in (("name", 60), ("occupation", 80), ("traits", 400), ("budget_note", 300))}
    if not said["name"] or not said["occupation"]:
        abort(400, "They need a name and a job.")
    try:
        said["age"] = min(max(int(request.form.get("age", "")), 16), 90)
    except ValueError:
        abort(400, "Ages need to be whole numbers.")
    # face is the name they were drawn from, so a new name is still the same person to look at.
    return jsonify(library.save_audience(id_, people=[p | said | {"face": p.get("face", p["name"])} if p["id"] == person else p for p in audience["people"]]))


@app.post("/a/<id_>/delete")
def delete_audience(id_):
    project = an_audience(id_)["project"]
    library.trash_audience(id_)
    return redirect(url_for("show_project", id_=project), 303)


# ---------- Tests ----------
def create_test(project_id, name=UNTITLED, action="buy", situation="", audiences=()):
    return proj.create(name, {"name": name, "project": project_id, "action": action, "situation": situation, "audiences": list(audiences)})


@app.post("/new")
def new_test():
    """An empty test in a project, asking whoever the project asked last."""
    known = all_projects()
    id_ = request.form.get("project") or (known[0]["id"] if known else new_project_for_me("My first project")["id"])
    a_project(id_)
    blank = next((s for s in library.tests(id_) if is_blank(s)), None)
    if blank:
        return redirect(f"/p/{blank}", 303)
    return redirect(f"/p/{create_test(id_, **like_last(id_)).name}", 303)


def like_last(project_id):
    """Who a new test asks, and what about: the same as the last one, or the first audience."""
    last = next(iter(overviews(project_id)), None)
    brief = proj.read_json(proj.PROJECTS_DIR / last["slug"] / "brief.json", {}) if last else {}
    here = [a["id"] for a in library.audiences(project_id)]
    asked = [a for a in brief.get("audiences", []) if a in here] or here[:1]
    return {"action": brief.get("action", g.prefs["action"]), "audiences": asked}


@app.post("/project/<id_>/show")
def show_them(id_):
    """A new test straight from the dashboard: pictures, and one version per line of text."""
    a_project(id_)
    lines = [line.strip()[:600] for line in request.form.get("words", "").splitlines() if line.strip()]
    pictures = request.files.getlist("file")
    if not lines and not pictures:
        abort(400, "Write something, paste a link or add a picture first.")
    if len(lines) + len(pictures) > proj.MAX_OPTIONS:
        abort(400, f"A test holds up to {proj.MAX_OPTIONS} versions. Each line counts as one.")
    path = create_test(id_, name=report.short(lines[0], 60) if lines else UNTITLED, **like_last(id_))
    try:
        for picture in pictures:
            proj.add_picture(path, picture.filename, picture.read())
        for line in lines:
            add_line(path, line)
    except ValueError as e:
        proj.trash(path)
        abort(400, str(e))
    return jsonify(url=f"/p/{path.name}")


def add_line(path, line):
    """Words are an option as they are. A link becomes a picture of its page."""
    if not capture.is_link(line):
        return proj.add_words(path, line)
    if hosting.address():
        raise ValueError("Links only work when Pretest runs on your own computer. Add a screenshot of the page instead.")
    filename, data = capture.page(line)
    name = proj.add_picture(path, filename, data)
    proj.set_label(path, name, filename.removesuffix(".png").replace(" ", "/"))
    return name


@app.get("/p/<slug>")
def stage(slug):
    now = state(slug)
    return render_template("stage.html", state=now, project=one_project(now["project"]["id"]))


@app.get("/p/<slug>/state")
def stage_state(slug):
    return jsonify(state(slug))


@app.post("/p/<slug>/brief")
def save_brief(slug):
    """Saves whichever fields are sent. The name can change at any time, the rest only between runs."""
    form = request.form
    path = project_dir(slug) if set(form) == {"name"} else editable(slug)
    brief = proj.read_json(path / "brief.json", {})
    changes = {key: text(key) for key in ("name", "situation") if key in form}
    if "name" in changes:
        changes["name"] = changes["name"][:120] or UNTITLED
    if "action" in form:
        if form["action"] not in llm.ACTIONS:
            abort(400, "Pick what the crowd would do.")
        changes["action"] = form["action"]
    if "audiences" in form:
        mine = [a["id"] for a in library.audiences(brief["project"])]
        changes["audiences"] = [id_ for id_ in mine if id_ in form["audiences"].split(",")][:3]
    proj.write_json(path / "brief.json", brief | changes)
    return jsonify(state(slug))


@app.post("/p/<slug>/options")
def add_option(slug):
    path = editable(slug)
    if len(proj.screenshots(path)) >= proj.MAX_OPTIONS:
        abort(400, f"A test holds up to {proj.MAX_OPTIONS} options.")
    picture, words = request.files.get("file"), request.form.get("words", "").strip()[:600]
    try:
        if picture:
            name = proj.add_picture(path, picture.filename, picture.read())
        elif words:
            name = add_line(path, words)
        else:
            abort(400, "Type something or add a picture first.")
    except ValueError as e:
        abort(400, str(e))
    brief = proj.read_json(path / "brief.json", {})
    if words and brief["name"] == UNTITLED:
        proj.write_json(path / "brief.json", brief | {"name": report.short(words, 60)})
    return jsonify(state(slug) | {"added": name})


@app.post("/p/<slug>/options/<name>")
def edit_option(slug, name):
    path = editable(slug)
    img, text = option_path(path, name), request.form.get("text", "").strip()[:600]
    if not text:
        abort(400, "An option can't be empty.")
    if img.name in proj.read_json(path / "options.json", {}):
        proj.set_words(path, img.name, text)
    else:
        proj.set_label(path, img.name, text[:80])
    return jsonify(state(slug))


@app.post("/p/<slug>/options/<name>/remove")
def remove_option(slug, name):
    path = editable(slug)
    proj.remove_option(path, option_path(path, name).name)
    return jsonify(state(slug))


@app.post("/p/<slug>/options/<name>/restore")
def restore_option(slug, name):
    path = editable(slug)
    if len(proj.screenshots(path)) >= proj.MAX_OPTIONS:
        abort(400, f"A test holds up to {proj.MAX_OPTIONS} options.")
    proj.restore_option(path, option_path(path, name, "removed").name)
    return jsonify(state(slug))


def crowd_in(path):
    """The audience a question or a real result is about: the one that was sent, or the first."""
    crowds = library.crowds(path)
    return next((c for c in crowds if c["id"] == request.form.get("audience")), None) or next(iter(crowds), None) or abort(400, "Pick an audience first.")


@app.post("/p/<slug>/options/<name>/real")
def save_real(slug, name):
    """How many real people saw this option (saw) and how many of them said yes (yes). Empty means none yet."""
    path = project_dir(slug)
    try:
        yes, saw = (int(request.form.get(key, "").replace(",", "").strip() or 0) for key in ("yes", "saw"))
    except ValueError:
        abort(400, "Use whole numbers.")
    if not 0 <= saw <= 10**9 or yes < 0:
        abort(400, "Use whole numbers from 0 up.")
    if yes > saw:
        abort(400, "More people said yes than saw it. Check the two numbers.")
    name, crowd = option_path(path, name).name, crowd_in(path)
    said = next(r for r in report.summarize(path, crowd) if r["name"] == name)
    proj.set_real(path, name, crowd["id"], yes, saw, said["said"] if said["said"] is not None else said["in_100"])
    return jsonify(state(slug))


@app.post("/p/<slug>/run")
def run_test(slug):
    path = editable(slug)
    ready(path)
    start(slug)
    return jsonify(state(slug))


def ready(path):
    if not proj.screenshots(path):
        abort(400, "Add at least one option first.")
    if not library.crowds(path):
        abort(400, "Pick an audience first.")


@app.post("/p/<slug>/stop")
def stop_run(slug):
    if is_running(slug):
        runs[slug]["stop"] = True
    return jsonify(state(slug))


@app.post("/p/<slug>/ask")
def ask_person(slug):
    path = project_dir(slug)
    question = request.form.get("question", "").strip()[:500]
    rows = report.summarize(path, crowd_in(path))
    row = next((r for r in rows if r["name"] == request.form.get("option")), None)
    voice = row and next((v for v in row["voices"] if v["persona"]["id"] == request.form.get("person")), None)
    if not voice or not question:
        abort(400, "Type a question first.")
    asker, img = exp.make_asker(spender()), path / "samples" / row["name"]
    said = "\n".join([voice["text"], *(f"Asked: {c['question']}\nYou said: {c['answer']}" for c in voice["chat"])])
    try:
        answer = llm.follow_up(
            asker, img.read_bytes(), proj.IMAGE_TYPES[img.suffix.lower()], voice["persona"], said, question
        )
    except Exception as e:  # noqa: BLE001 - shown to the user in the UI
        return jsonify(error=f"No answer came back: {e}"), 502
    proj.add_chat(path, voice["key"], question, report.plain(answer))
    return jsonify(state(slug))


@app.post("/p/<slug>/copy")
def copy_test(slug):
    path = project_dir(slug)
    made = proj.duplicate(path, f"{proj.read_json(path / 'brief.json', {})['name']} (copy)"[:80])
    return jsonify(url=f"/p/{made.name}")


@app.post("/p/<slug>/better")
def better_test(slug):
    """New wordings against the best one so far, in a test of their own."""
    path = editable(slug)
    crowd = crowd_in(path)
    words = {o["name"]: o["words"] for o in proj.options(path)}
    rows = [r for r in report.summarize(path, crowd) if r["in_100"] is not None and words[r["name"]]]
    if not rows:
        abort(400, "Only words can be rewritten. Run a test with words first.")
    rows.sort(key=lambda r: -r["in_100"])
    brief = proj.read_json(path / "brief.json", {})
    who = f"{crowd['audience'].rstrip('.')}, ages {crowd['age_min']} to {crowd['age_max']}"
    tried = [(words[r["name"]], f"about {r['in_100']} in 100 {llm.ACTIONS[brief['action']]}") for r in rows]
    heard = [v["text"] for r in rows[:2] for v in r["voices"][:5]]
    new = written(lambda asker: llm.write_versions(asker, who, brief["action"], tried, heard))
    asked = {k: brief[k] for k in ("action", "situation", "audiences") if k in brief}
    made = create_test(brief["project"], name=f"{brief['name'].removesuffix(', improved')}, improved"[:80], **asked)
    for version in [tried[0][0], *new]:
        proj.add_words(made, version)
    start(made.name)
    return jsonify(url=f"/p/{made.name}")


@app.post("/p/<slug>/delete")
def delete_test(slug):
    path = editable(slug)
    home_ = proj.read_json(path / "brief.json", {})["project"]
    proj.trash(path)
    return redirect(url_for("show_project", id_=home_), 303)


# ---------- Spreadsheets ----------
def test_rows(slug):
    """One test as rows for a spreadsheet, without the column names."""
    now, name = state(slug), proj.read_json(proj.PROJECTS_DIR / slug / "brief.json", {})["name"]
    for c in now["crowds"]:
        for o in sorted((o for o in c["options"] if o["in_100"] is not None), key=lambda o: -o["in_100"]):
            why, real = o["why"] or {"pull": [], "push": []}, o["counts"] or [None, None]
            yield [name, "Versions", c["name"], o["label"], o["in_100"], *o["likely"], f"would {now['brief']['action']}", None, real[1], real[0], "; ".join(why["pull"]), "; ".join(why["push"])]


def study_rows(study):
    now, price = studies.view(study), study["kind"] == "price"
    labels = [studies.money(p, study["currency"]) for p in study["prices"]] if price else study["choices"]
    unit = f"would {study['action']}" if price else "chance to win" if study["kind"] == "headline" else "pick this"
    for c in now["crowds"]:
        for i, label in enumerate(labels):
            real = (c["real"][i] if price else [c["real"][i], sum(c["real"])]) if c["real"] else [None, None]
            low, high = c["likely"][i] if "likely" in c else (None, None)
            yield [study["name"], study["kind"].capitalize(), c["crowd"]["name"], label, c["in_100"][i], low, high, unit, c["earn"][i] if price else None, real[1], real[0], None if price else c["why"][i], None]


COLUMNS = ["Test", "Kind", "Audience", "Version", "In 100", "Likely from", "Likely to", "What the number means", "Money from 100 people", "Real people asked", "Real yes", "Why they would", "Why they wouldn't"]


def as_csv(rows, name):
    return send_file(io.BytesIO(sheets.write([COLUMNS, *rows])), "text/csv", as_attachment=True, download_name=f"{proj.slugify(name)[:60]}.csv")


@app.get("/p/<slug>/results.csv")
def test_sheet(slug):
    path = project_dir(slug)
    return as_csv(test_rows(path.name), path.name)


@app.get("/s/<id_>/results.csv")
def study_sheet(id_):
    study = a_study(id_)
    return as_csv(study_rows(study), study["name"])


def project_rows(id_):
    for slug in library.tests(id_):
        yield from test_rows(slug)
    for study in library.studies(id_):
        yield from study_rows(study)


@app.get("/project/<id_>/results.csv")
def project_sheet(id_):
    return as_csv(project_rows(id_), a_project(id_)["name"])


@app.post("/p/<slug>/import")
def import_results(slug):
    """Real numbers from an analytics export, matched to the versions by name."""
    path, file = project_dir(slug), request.files.get("file")
    crowd = crowd_in(path)
    if not file:
        abort(400, "Choose a CSV file first.")
    try:
        found = sheets.read_results(file.read(5_000_000))
    except ValueError as e:
        abort(400, str(e))
    rows = {r["name"]: r for r in report.summarize(path, crowd)}
    matched, lost = sheets.match(found, [(o["name"], o["words"] or o["label"]) for o in proj.options(path)])
    if not matched:
        abort(400, f"No row is named like a version here. The file has {report.short(', '.join(lost), 90)}. Use your versions’ words, or A, B and C.")
    for name, row in matched.items():
        if row["yes"] > row["saw"]:
            abort(400, f"“{report.short(row['label'], 40)}” has more conversions than visitors. Check the columns.")
    for name, row in matched.items():
        said = rows[name]
        proj.set_real(path, name, crowd["id"], row["yes"], row["saw"], said["said"] if said["said"] is not None else said["in_100"])
    return jsonify(state(slug) | {"matched": len(matched), "lost": lost[:5]})


# ---------- Questions and prices ----------
def a_study(id_):
    study = library.study(id_) or abort(404)
    a_project(study["project"])
    return study


def study_key(id_):
    return f"study {id_}"


def start_study(id_):
    begin(study_key(id_), lambda progress, who: studies.run(id_, exp.make_asker(who), exp.make_forecaster(who), progress))


def study_state(id_):
    study = a_study(id_)
    return studies.view(study) | {"links": links_about(f"study/{id_}"), "run": {"state": "idle"} | {k: v for k, v in runs.get(study_key(id_), {}).items() if k not in ("stop", "who")}}


def amount(field, needed=True):
    """A price as people type it: 1,299 or $4.99."""
    typed = re.sub(r"[^\d.]", "", sent().get(field, "").replace(",", ""))
    if not typed and not needed:
        return 0.0
    try:
        value = float(typed)
    except ValueError:
        abort(400, "Prices need to be numbers, like 4.99.")
    return value if value <= 10**7 else abort(400, "That price is too high to ask about.")


def lines(field, most):
    return list(dict.fromkeys(" ".join(line.split())[:most] for line in sent().get(field, "").splitlines() if line.strip()))


def study_fields():
    if sent().get("kind") == "price":
        what, low, high = text("what", 300), amount("low"), amount("high")
        if not what:
            abort(400, "Say what you’re selling first.")
        if not 0 < low < high:
            abort(400, "The highest price has to be above the lowest, and both above zero.")
        action = sent().get("action") if sent().get("action") in ("buy", "sign up") else "buy"
        return {
            "kind": "price", "name": proj.one_line(what, 70), "what": what, "action": action, "prices": prices.ladder(low, high),
            "currency": text("currency", 4) or g.prefs["currency"], "cost": amount("cost", needed=False),
        }
    if sent().get("kind") == "headline":
        headlines = lines("choices", 200)
        if not 2 <= len(headlines) <= studies.MAX_HEADLINES:
            abort(400, f"Write 2 to {studies.MAX_HEADLINES} headlines for the same thing, one per line.")
        return {"kind": "headline", "name": headlines[0][:70], "text": "Which headline gets the most clicks?", "choices": headlines}
    asked, scale = text("text", 400), studies.SCALES.get(sent().get("scale"))
    choices = scale or lines("choices", 120)
    if not asked:
        abort(400, "Write your question first.")
    if not 2 <= len(choices) <= studies.MAX_CHOICES:
        abort(400, f"A question needs 2 to {studies.MAX_CHOICES} answers to pick from, one per line.")
    return {"kind": "question", "name": proj.one_line(asked, 70), "text": asked, "choices": choices, "scale": bool(scale)}


@app.post("/project/<id_>/studies")
def new_study(id_):
    a_project(id_)
    return jsonify(url=f"/s/{make_study(id_, request.form.getlist('audience'))['id']}")


def make_study(project_id, audiences):
    fields, here = study_fields(), {a["id"] for a in library.audiences(project_id)}
    asked = [a for a in audiences if a in here][:4] or like_last(project_id)["audiences"]
    if not asked:
        abort(400, "Add an audience first.")
    spender()
    study = library.create_study(project_id, fields.pop("name"), audiences=asked, **fields)
    start_study(study["id"])
    return study


@app.get("/s/<id_>")
def show_study(id_):
    now = study_state(id_)
    project = one_project(now["project"])
    groups = [g | study_people(now, g["id"]) for g in project["groups"] if g["id"] in now["audiences"]]
    others = [{"id": g["id"], "name": g["name"]} for g in project["groups"]]
    return render_template("study.html", study=now, project=project, groups=groups, others=others)


def study_people(now, audience_id):
    """The people of an audience as they answered this study. Whoever gave the first answer is in colour."""
    crowd = next((c for c in now["crowds"] if c["id"] == audience_id), None)
    if not crowd:
        return {"test": None}
    chosen = crowd["top"] if now["kind"] != "price" else 1 + max((i for i, p in enumerate(now["prices"]) if p <= crowd["price"]), default=0)
    people = []
    for p in crowd["crowd"]["people"]:
        said = crowd["people"][p["id"]]
        yes = said["answer"] == chosen if now["kind"] != "price" else said["answer"] >= chosen
        people.append({k: p[k] for k in ("id", "name", "age", "occupation")} | {
            "face": p.get("face"), "look": f"{p['budget_note']} {p['traits']}", "said": said["said"], "stance": "yes" if yes else "no", "about": crowd["asked"][said["answer"]],
        })
    return {"people": people, "test": None}


@app.get("/s/<id_>/state")
def study_now(id_):
    return jsonify(study_state(id_))


def idle_study(id_):
    study = a_study(id_)
    if is_running(study_key(id_)):
        abort(400, "The crowd is still answering.")
    return study


@app.post("/s/<id_>/run")
def run_study(id_):
    """Asks whoever has not answered yet. audience adds one more audience first."""
    study = idle_study(id_)
    if extra := request.form.get("audience"):
        if an_audience(extra)["project"] != study["project"]:
            abort(404)
        if len({*study["audiences"], extra}) > 4:
            abort(400, "Up to four audiences fit side by side.")
        library.save_study(id_, audiences=list(dict.fromkeys([*study["audiences"], extra])))
    start_study(id_)
    return jsonify(study_state(id_))


@app.post("/s/<id_>")
def edit_study(id_):
    """New words are a new question, so everyone is asked again. A new cost or name only changes the sums."""
    study = idle_study(id_)
    if set(request.form) == {"cost"}:
        library.save_study(id_, cost=amount("cost", needed=False))
        return jsonify(study_state(id_))
    fields = study_fields()
    if fields["kind"] != study["kind"]:
        abort(400, "Start a new one for that.")
    library.save_study(id_, results={}, real={}, **fields)
    start_study(id_)
    return jsonify(study_state(id_))


@app.post("/s/<id_>/copy")
def copy_study(id_):
    """The same question again, ready to change."""
    study = a_study(id_)
    kept = {k: v for k, v in study.items() if k not in ("id", "name", "made", "project", "results", "real")}
    return jsonify(url=f"/s/{library.create_study(study['project'], study['name'], **kept)['id']}")


@app.post("/s/<id_>/better")
def better_study(id_):
    """New headlines against the best one, in a study of their own."""
    study = idle_study(id_)
    if study["kind"] != "headline" or not study["results"]:
        abort(400, "Run the headlines first.")
    versions = written(lambda asker: studies.improve(id_, asker))
    made = library.create_study(study["project"], versions[0][:70], kind="headline", text=study["text"], choices=versions, audiences=study["audiences"], after=id_)
    start_study(made["id"])
    return jsonify(url=f"/s/{made['id']}")


def written(job):
    who = spender()
    try:
        return job(exp.make_writer(who))
    except llm.QuotaExhausted as e:
        abort(400, str(e))
    except Exception:
        app.logger.exception("writing new versions failed")
        abort(400, "No new versions this time. Try again in a moment.")


@app.post("/s/<id_>/delete")
def delete_study(id_):
    project = idle_study(id_)["project"]
    library.trash_study(id_)
    return redirect(url_for("show_project", id_=project), 303)


# ---------- Links for other people ----------
def links_about(about):
    """[{id, kind, audience, url, on, ...}] of the links to one test or study, for whoever may change them."""
    return [link_view(link) for link in links.every(about=about)]


def link_view(link):
    page = {"vote": "outside.vote", "result": "outside.result", "join": "join"}[link["kind"]]
    shown = {k: link[k] for k in ("id", "kind", "audience", "on")} | {k: link.get(k, "") for k in ("hello", "thanks", "quiet")}
    return shown | {"url": url_for(page, id_=link["id"], _external=True), "comments": [c | {"at": day(c["at"])} for c in link.get("comments", [])]}


def a_link(id_):
    link = links.find(id_) or abort(404)
    a_project(link["project"])
    return link


@app.post("/p/<slug>/links")
def link_test(slug):
    path = project_dir(slug)
    audience = crowd_in(path)["id"] if request.form.get("kind") == "vote" else None
    if audience and not proj.screenshots(path):
        abort(400, "Add a version first.")
    return new_link(proj.read_json(path / "brief.json", {})["project"], f"test/{path.name}", audience)


@app.post("/s/<id_>/links")
def link_study(id_):
    study = a_study(id_)
    asked = request.form.get("audience")
    audience = (asked if asked in study["audiences"] else study["audiences"][0]) if request.form.get("kind") == "vote" else None
    return new_link(study["project"], f"study/{id_}", audience)


def new_link(project, about, audience):
    kind = request.form.get("kind")
    if kind not in ("vote", "result"):
        abort(400, "Pick what the link is for.")
    return jsonify(link_view(links.make(kind, project, about, audience)))


@app.post("/links/<id_>")
def change_link(id_):
    """on and quiet are 1 or 0. hello and thanks are what the page says before and after an answer."""
    a_link(id_)
    flags = {k: request.form[k] == "1" for k in ("on", "quiet") if k in request.form}
    words = {k: text(k, 300) for k in ("hello", "thanks") if k in request.form}
    return jsonify(link_view(links.change(id_, **flags, **words)))


@app.post("/links/<id_>/comments/<comment>/delete")
def delete_comment(id_, comment):
    a_link(id_)
    return jsonify(link_view(links.forget_comment(id_, comment)))


# ---------- Working together ----------
@app.post("/project/<id_>/invite")
def invite(id_):
    owned(id_)
    if not accounts.ready:
        abort(400, "People need to sign in before they can join. Set up sign-in first.")
    return jsonify(link_view(links.make("join", id_)))


@app.get("/join/<id_>")
def join(id_):
    project = library.project((links.live(id_, "join") or abort(404))["project"])
    if mine(project):
        return redirect(url_for("show_project", id_=project["id"]), 303)
    host = (accounts.account(project["owner"]) or {"name": "Someone"})["name"]
    return render_template("join.html", project=project, host=host, look={"tint": project["tint"], "place": library.place(project)}, brand={})


@app.post("/join/<id_>")
def accept(id_):
    project = library.project((links.live(id_, "join") or abort(404))["project"])
    if not mine(project):
        library.save_project(project["id"], members=[*project.get("members", []), me()])
    return redirect(url_for("show_project", id_=project["id"]), 303)


@app.post("/project/<id_>/members/<member>/remove")
def remove_member(id_, member):
    """The owner can remove anyone. Everyone can leave."""
    project = a_project(id_) if member == me() else owned(id_)
    library.save_project(id_, members=[m for m in project.get("members", []) if m != member])
    return jsonify(url="/" if member == me() else f"/project/{id_}")


def team(project):
    """[{id, name, email, owner}] of everyone in a project, the owner first."""
    ids = [project.get("owner"), *project.get("members", [])]
    known = {a["id"]: a for a in accounts.everyone()} if accounts.ready else {}
    return [{"id": i, "name": known[i]["name"], "email": known[i]["email"], "owner": i == project.get("owner")} for i in ids if i in known]


@app.get("/record")
def record():
    return render_template("record.html", record=report.track_record([slug for p in my_projects() for slug in library.tests(p["id"])]))


@app.get("/p/<slug>/img/<name>")
def picture(slug, name):
    return send_from_directory(project_dir(slug) / "samples", name)


@app.get("/p/<slug>/report")
def show_report(slug):
    return report.build_html(project_dir(slug), g.nonce)


# ---------- For code ----------
def as_result(slug):
    """A test for programs: short, and the same shape every time."""
    now = state(slug)
    return {
        "test": slug, "url": f"{request.host_url}p/{slug}", "status": now["run"]["state"], "error": now["run"].get("error"),
        "name": now["brief"]["name"], "action": now["brief"]["action"],
        "audiences": [{
            "audience": c["name"], "verdict": c["verdict"],
            "winner": next((o["label"] for o in c["options"] if o["name"] == c["leader"]), None) if (c["verdict"] or {}).get("kind") == "clear" else None,
            "options": [{"option": o["label"], "in_100": o["in_100"], "likely": o["likely"], "why": o["why"]} for o in c["options"]],
        } for c in now["crowds"]],
    }


@app.post("/api/tests")
def api_run():
    """{"audience": id, "options": [text, ...], "action": "click"} starts a test. Several audiences: "audiences"."""
    # Insisting on JSON keeps other web pages from starting tests through the visitor's browser.
    if not request.is_json or not isinstance(request.json, dict):
        abort(400, "Send JSON.")
    asked = request.json
    found = [library.audience(str(id_)) for id_ in asked.get("audiences") or [asked.get("audience")]]
    if not found or not all(found) or len({a["project"] for a in found}) != 1 or not mine(library.project(found[0]["project"])):
        abort(400, "Send the id of an audience, or of several from one project.")
    options = asked.get("options")
    if not isinstance(options, list) or not all(isinstance(o, str) and o.strip() for o in options) or not 1 <= len(options) <= proj.MAX_OPTIONS:
        abort(400, f"Send 1 to {proj.MAX_OPTIONS} options as text.")
    if asked.get("action", "click") not in llm.ACTIONS:
        abort(400, f"The action is one of: {', '.join(llm.ACTIONS)}.")
    spender()
    path = create_test(
        found[0]["project"], name=report.short(str(asked.get("name") or options[0]), 60), action=asked.get("action", "click"),
        situation=report.short(str(asked.get("situation", "")), 400), audiences=[a["id"] for a in found][:3],
    )
    for words in options:
        proj.add_words(path, words.strip()[:600])
    start(path.name)
    return jsonify(as_result(path.name)), 202


@app.get("/api/tests/<slug>")
def api_result(slug):
    return jsonify(as_result(slug))


def study_as_result(id_):
    now = study_state(id_)
    labels = now["prices"] if now["kind"] == "price" else now["choices"]
    return {
        "study": id_, "url": f"{request.host_url}s/{id_}", "status": now["run"]["state"], "error": now["run"].get("error"),
        "kind": now["kind"], "name": now["name"], "result": now["headline"],
        "audiences": [{
            "audience": c["crowd"]["name"], **({"best_price": c["price"]} if now["kind"] == "price" else {}),
            "answers": [{"answer": label, "in_100": n} for label, n in zip(labels, c["in_100"], strict=True)],
        } for c in now["crowds"]],
    }


@app.post("/api/studies")
def api_study():
    """{"audience": id, "kind": "question" | "headline" | "price", ...the fields of the app's own box}."""
    if not request.is_json or not isinstance(request.json, dict):
        abort(400, "Send JSON.")
    asked = request.json
    found = library.audience(str(asked.get("audience")))
    if not found or not mine(library.project(found["project"])):
        abort(400, "Send the id of an audience.")
    if asked.get("kind") not in studies.VIEWS:
        abort(400, f"The kind is one of: {', '.join(studies.VIEWS)}.")
    g.fields = {k: "\n".join(map(str, v)) if isinstance(v, list) else str(v) for k, v in asked.items()}
    return jsonify(study_as_result(make_study(found["project"], [found["id"]])["id"])), 202


@app.get("/api/studies/<id_>")
def api_study_result(id_):
    return jsonify(study_as_result(id_))


# ---------- Your account ----------
@app.get("/account")
def my_account():
    each, _ = spending.limits()
    used = spending.this_month(me())
    return render_template("account.html", choices=prefs.CHOICES, paid=spending.paid(), used=used, share=min(100, round(100 * used["dollars"] / each)) if each else 0)


@app.post("/account/prefs")
def save_prefs():
    return jsonify(prefs.save(g.account, request.form))


@app.post("/account/name")
def rename_me():
    name = text("name", 60) or abort(400, "Write a name first.")
    if not g.account:
        abort(400, "There is no account to rename without signing in.")
    return jsonify(name=accounts.change(me(), name=name)["name"])


@app.post("/account/key")
def renew_key():
    if not g.account:
        abort(400, "On this computer you don’t need a key.")
    return jsonify(key=accounts.new_key(me())["key"])


@app.get("/account/data.zip")
def my_data():
    """Everything in the projects someone made, as files."""
    out = tempfile.SpooledTemporaryFile(20_000_000)  # noqa: SIM115 - send_file closes it
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as pack:
        def add(name, data):
            pack.writestr(name, json.dumps(data, indent=2, ensure_ascii=False))
        if g.account:
            add("account.json", {k: g.account[k] for k in ("name", "email", "made")} | {"prefs": g.prefs})
        for project in my_projects():
            if accounts.ready and project.get("owner") != me():
                continue
            home_ = project["id"]
            add(f"{home_}/project.json", project)
            add(f"{home_}/audiences.json", library.audiences(home_))
            add(f"{home_}/questions-and-prices.json", library.studies(home_))
            pack.writestr(f"{home_}/results.csv", sheets.write([COLUMNS, *project_rows(home_)]))
            for slug in library.tests(home_):
                for file in sorted((proj.PROJECTS_DIR / slug).rglob("*")):
                    if file.is_file():
                        pack.write(file, f"{home_}/tests/{file.relative_to(proj.PROJECTS_DIR)}")
    out.seek(0)
    return send_file(out, "application/zip", as_attachment=True, download_name=f"pretest-{date.today():%Y-%m-%d}.zip")


@app.post("/account/delete")
def delete_me():
    """The account and every project it made, for good."""
    if not g.account:
        abort(400, "There is no account here. Delete your projects one by one instead.")
    if request.form.get("sure", "").strip().lower() != "delete":
        abort(400, "Type delete to confirm.")
    if any(r["state"] == "running" and r.get("who") == me() for r in runs.values()):
        abort(400, "One of your tests is still running. Stop it first.")
    library.erase(me())
    accounts.remove(me())
    session.clear()
    return jsonify(url="/sign-in")


if __name__ == "__main__":
    library.adopt_strays()
    pick_up()
    app.run(port=5050, debug=False)
