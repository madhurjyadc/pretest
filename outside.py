"""The pages people can open without an account: answering a vote link, and reading a shared result.

Every address in here is open to the world. A page only opens with a link that someone made and
left switched on, and it shows nothing but the one thing that link is about.
"""

from flask import (
    Blueprint,
    abort,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)

import library
import limits
import links
import project as proj
import report
import studies

pages = Blueprint("outside", __name__)
REMEMBER = 20  # answered links kept in the visitor's own cookie


def open_link(id_, kind):
    return links.live(id_, kind) or abort(404)


def page(template, link, status=200, **values):
    project = library.project(link["project"])
    look = {"tint": project["tint"], "place": library.place(project)}
    return render_template(template, link=link, look=look, brand=project.get("brand") or {}, **values), status


# ---------- Real people answer ----------
def remember(id_, **what):
    votes = session.get("votes", {})
    votes[id_] = votes.get(id_, {}) | what
    session["votes"] = dict(list(votes.items())[-REMEMBER:])


@pages.get("/v/<id_>")
def vote(id_):
    link = open_link(id_, "vote")
    mine = session.get("votes", {}).get(id_, {})
    if mine.get("done"):
        return page("vote.html", link, card=None)
    card = next((c for c in links.ballot(link) if c["show"] == mine.get("show")), None) or links.hand_out(link)
    if not card:
        abort(404)
    remember(id_, show=card["show"])
    where = proj.read_json(links.thing(link) / "brief.json", {}).get("situation", "") if link["about"].startswith("test/") else ""
    return page("vote.html", link, card=card, where=where)


@pages.post("/v/<id_>")
def take_vote(id_):
    link = open_link(id_, "vote")
    mine = session.get("votes", {}).get(id_, {})
    if mine.get("done"):
        return redirect(url_for("outside.vote", id_=id_), 303)
    if limits.too_often(f"vote {id_}", request.remote_addr, 40, 3600):
        return page("vote.html", link, 429, card=None, problem="Many people answered from here just now. Please try again later.")
    choice = request.form.get("choice", "")
    if not mine.get("show") or not choice.isdigit():
        return redirect(url_for("outside.vote", id_=id_), 303)
    if links.answer(link, mine["show"], int(choice), forecast_of(link, mine["show"])):
        remember(id_, done=True)
    return redirect(url_for("outside.vote", id_=id_), 303)


def forecast_of(link, name):
    """What the forecast said about an option before these answers came in."""
    if not link["about"].startswith("test/"):
        return None
    path = links.thing(link)
    crowd = next((c for c in library.crowds(path) if c["id"] == link["audience"]), None)
    row = next((r for r in report.summarize(path, crowd) if r["name"] == name), None) if crowd else None
    return row and (row["said"] if row["said"] is not None else row["in_100"])


@pages.get("/v/<id_>/img/<name>")
def vote_picture(id_, name):
    return picture(open_link(id_, "vote"), name)


def picture(link, name):
    if not link["about"].startswith("test/"):
        abort(404)
    return send_from_directory(links.thing(link) / "samples", name)


# ---------- Reading a result ----------
@pages.get("/r/<id_>")
def result(id_):
    link = open_link(id_, "result")
    return page("shared.html", link, results=results_of(link), sent="thanks" in request.args)


@pages.post("/r/<id_>")
def add_comment(id_):
    link = open_link(id_, "result")
    if link.get("quiet"):
        abort(404)
    name, words = (" ".join(request.form.get(k, "").split())[:most] for k, most in (("name", 60), ("words", 1000)))
    if not name or not words:
        return page("shared.html", link, 400, results=results_of(link), problem="Write your name and a comment.")
    if limits.too_often("comment", request.remote_addr, 10, 3600):
        return page("shared.html", link, 429, results=results_of(link), problem="That’s a lot of comments. Please try again later.")
    try:
        links.comment(id_, name, words)
    except ValueError as e:
        return page("shared.html", link, 400, results=results_of(link), problem=str(e))
    return redirect(url_for("outside.result", id_=id_, thanks=1) + "#comments", 303)


@pages.get("/r/<id_>/img/<name>")
def result_picture(id_, name):
    return picture(open_link(id_, "result"), name)


def results_of(link):
    """One result for each audience, the same shape for tests, questions, headlines and prices:
    {"name", "who", "headline", "sentence", "unit", "rows": [{label, picture, n, low, high, note, why, top}], "quotes"}."""
    found = links.thing(link)
    return study_results(found) if link["about"].startswith("study/") else test_results(found)


def _who(crowd):
    return f"{crowd['audience'].rstrip('.')}, aged {crowd['age_min']} to {crowd['age_max']}"


def _reasons(why):
    said = (("Drawn in by", why["pull"][:2]), ("Put off by", why["push"][:2]))
    return " ".join(f"{start}: {', '.join(x[:1].lower() + x[1:] for x in points)}." for start, points in said if points)


def test_results(path):
    brief, results = proj.read_json(path / "brief.json", {}), []
    for crowd in library.crowds(path):
        rows = [r for r in report.summarize(path, crowd) if r["in_100"] is not None]
        if not rows:
            continue
        verdict, best = report.verdict(rows, library.sure(brief["project"])), rows[0]
        name = f"“{report.short(best['label'], 60)}”"
        if verdict["kind"] == "one":
            headline, sentence = f"{best['in_100']} in 100 would {brief['action']}", ""
        elif verdict["kind"] == "clear":
            headline = f"Go with {name}"
            sentence = f"{best['in_100']} in 100 would {brief['action']}, against {rows[1]['in_100']} for the next one. It should win about {verdict['chance']} launches in 100."
        else:
            headline, sentence = "Too close to call", f"{name} is ahead by {verdict['lead']}, which is too little to be sure."
        results.append({
            "name": brief["name"], "who": _who(crowd), "headline": headline, "sentence": sentence, "unit": f"would {brief['action']}, in 100",
            "rows": [{
                "label": r["label"], "picture": None if r["words"] else r["name"], "n": r["in_100"], "low": r["likely"][0], "high": r["likely"][1], "top": r is best,
                "note": f"Real people: {r['counts'][0]} of {r['counts'][1]} said yes" if r["counts"] else "",
                "why": _reasons(r["why"]) if r["why"] else "",
            } for r in rows],
            "quotes": [{"who": f"{v['persona']['name']}, {v['persona']['age']}", "about": best["label"], "said": v["text"]} for v in best["voices"][:3] + best["voices"][-3:]][:6],
        })
    return results


def study_results(study):
    now, results = studies.view(study), []
    for c in now["crowds"]:
        price = study["kind"] == "price"
        labels = [studies.money(p, study["currency"]) for p in study["prices"]] if price else study["choices"]
        best = min(range(len(labels)), key=lambda i: abs(study["prices"][i] - c["price"])) if price else c["top"]
        notes = [f"{studies.money(round(e), study['currency'])} from 100 people" for e in c["earn"]] if price else c["why"]
        results.append({
            "name": study["what"] if price else study["text"], "who": _who(c["crowd"]), "headline": studies.headline(study, [c]), "sentence": "",
            "unit": f"would {study['action']}, in 100" if price else "wins, in 100" if study["kind"] == "headline" else "in 100",
            "rows": [{
                "label": label, "picture": None, "n": c["in_100"][i], "low": c["likely"][i][0] if "likely" in c else None,
                "high": c["likely"][i][1] if "likely" in c else None, "top": i == best, "note": "", "why": notes[i],
            } for i, label in sorted(enumerate(labels), key=lambda x: 0 if price or study.get("scale") else -c["in_100"][x[0]])],
            "quotes": [{"who": f"{p['name']}, {p['age']}", "about": c["asked"][c["people"][p["id"]]["answer"]], "said": c["people"][p["id"]]["said"]} for p in c["crowd"]["people"][:6]],
        })
    return results
