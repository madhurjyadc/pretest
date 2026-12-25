"""Asking a crowd a question with several answers, which headline it would click, or what it would pay.

A study lives in library.py: {id, name, made, project, kind, audiences, ..., results}.
    kind "question": text, choices, scale (True when the choices are the steps of a rating)
    kind "headline": choices, the headlines
    kind "price":    what, action, prices, currency, cost
results holds one entry for each audience, with the audience copied in as it was asked:
{audience id: {"crowd": {...}, "shares": [...], "people": {...}, "why": [...]}}
"""

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import library
import llm
import odds
import prices
import project as proj
import run_experiment as exp

MAX_CHOICES = 8
PEOPLE = 10
MAX_HEADLINES = 6
PAST, DECK, WORKERS = 100, 30, 4
saving = threading.Lock()
SCALES = {
    "good": ["1, very bad", "2", "3", "4", "5, very good"],
    "likely": ["1, not at all likely", "2", "3", "4", "5, very likely"],
    "agree": ["1, strongly disagree", "2", "3", "4", "5, strongly agree"],
    "easy": ["1, very hard", "2", "3", "4", "5, very easy"],
}


def seats(shares, count=PEOPLE):
    """How many of ten people stand for each share, adding up to exactly ten."""
    exact = np.asarray(shares, float) / sum(shares) * count
    whole = np.floor(exact).astype(int)
    for i in np.argsort(whole - exact, kind="stable")[: count - whole.sum()]:
        whole[i] += 1
    return whole.tolist()


def money(amount, currency):
    text = f"{amount:,.0f}" if float(amount).is_integer() else f"{amount:,.2f}"
    return f"{currency}{text}" if not currency[-1:].isalpha() else f"{currency} {text}"


def _crowd_words(audience):
    return f"{audience['audience'].rstrip('.')}, ages {audience['age_min']} to {audience['age_max']}"


def _price_shares(study, audience, asker, forecaster):
    """Would they buy at each price. Real answers about other things help when they are of the same kind."""
    kinds = {name: k["about"] for name, k in library.known_crowds().items() if k["action"] == study["action"]}
    card = proj.word_card(f"{study['what']}. {money(study['prices'][0], study['currency'])}")
    kind = llm.same_kind(asker, card, "image/png", audience["audience"], study["action"], kinds) if kinds else None
    past = {}
    for what, share in library.known_crowds().get(kind, {}).get("results", []):
        thing, _, price = what.rpartition(": ")
        past.setdefault(thing, []).append((f"at {price}", share))
    crowd = _crowd_words(audience) + (f" (really known about them: {audience['facts']})" if audience["facts"] else "")
    options = [(study["what"], [(f"at {money(p, study['currency'])}", None) for p in study["prices"]])]
    question = f"For one thing at one price, each person answered: would you {llm.ACTIONS[study['action']]}, yes or no?"
    return llm.forecast_crowd(forecaster, crowd, question, options, [(k, sorted(v)) for k, v in past.items()]), kind


def _alike(a, b):
    a, b = ({w for w in re.findall(r"\w+", x.lower()) if len(w) > 3} for x in (a, b))
    return bool(a and b) and len(a & b) > 0.4 * min(len(a), len(b))


def _clicks(study, audience, forecaster):
    """Clicks per 1,000 for each headline. Each is forecast on its own, among real headlines of other
    stories, after 100 real past tests: the way that was right 9 times in 10 on tests it had never seen."""
    past = [pair for pair in library.known_headlines() if not any(_alike(old, new) for _, old in pair for new in study["choices"])]
    others = [pair[i % 2][1] for i, pair in enumerate(past[PAST:])][: DECK - 1]
    past = [pair[:: 1 if i % 2 else -1] for i, pair in enumerate(past[:PAST])]
    middle = len(others) // 2

    def one(headline):
        return llm.forecast_clicks(forecaster, [*others[:middle], headline, *others[middle:]], past, _crowd_words(audience))[middle]

    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(one, study["choices"]))


def _ask_one(study, audience_id, asker, forecaster, step):
    """Everything one audience says to a study, saved as soon as it is there."""
    if not library.audience(audience_id)["people"]:
        exp.make_people(audience_id, asker)
    step()
    audience, extra = library.audience(audience_id), {}
    if study["kind"] == "price":
        shares, extra["alike"] = _price_shares(study, audience, asker, forecaster)
        question = f"What is the most you would pay for this: {study['what']}?"
        choices = ["Nothing, not for me", *(f"Up to {money(p, study['currency'])}" for p in study["prices"])]
        split = prices.limits(prices.fit(study["prices"], shares)(study["prices"]))
    elif study["kind"] == "headline":
        question, choices = "Which of these headlines would you click first?", study["choices"]
        split = shares = _clicks(study, audience, forecaster)
    else:
        question, choices = study["text"], study["choices"]
        split = shares = llm.forecast_answers(forecaster, _crowd_words(audience), [(question, choices)], audience["facts"])[0]
    step()
    spoken = llm.answer_as(asker, _crowd_words(audience), audience["people"], question, choices, seats(split, len(audience["people"])))
    found = {"crowd": library.as_asked(audience), "shares": shares, "asked": choices, "at": time.time(), **spoken, **extra}
    with saving:
        library.save_study(study["id"], results=library.study(study["id"])["results"] | {audience_id: found})
    step()


def run(id_, asker, forecaster, on_progress=lambda done, total: None):
    """Asks every audience that has no result yet. Finished audiences are kept if it stops halfway."""
    study = library.study(id_)
    todo = [a for a in study["audiences"] if a not in study["results"] and library.audience(a)]
    done = 0

    def step():
        nonlocal done
        with saving:
            done += 1
        on_progress(done, 3 * len(todo))

    on_progress(0, 3 * len(todo))
    with ThreadPoolExecutor(2) as pool:
        for finished in [pool.submit(_ask_one, study, a, asker, forecaster, step) for a in todo]:
            finished.result()


def improve(id_, asker):
    """New headlines or answers to try against the best one: [best, *new]."""
    study = view(library.study(id_))
    crowd = study["crowds"][0]
    order = sorted(range(len(study["choices"])), key=lambda i: -crowd["in_100"][i])
    tried = [(study["choices"][i], f"about {crowd['clicks'][i]} clicks per 1,000 visitors") for i in order]
    words = _crowd_words(crowd["crowd"])
    return [tried[0][0], *llm.write_versions(asker, words, "click", tried, [f"on “{study['choices'][i]}”: {crowd['why'][i]}" for i in order])]


def _question_view(study, found):
    shares = found["shares"]
    order = sorted(range(len(shares)), key=lambda i: -shares[i])
    chances = odds.chances(shares, spread=odds.ANSWER_SPREAD)
    view = {
        "in_100": _whole(shares), "top": order[0], "second": order[1],
        "likely": [[round(100 * end) for end in odds.likely(s, spread=odds.ANSWER_SPREAD)] for s in shares],
        "clear": round(100 * chances[order[0]]) >= library.sure(study["project"]), "chance": min(99, round(100 * chances[order[0]])),
    }
    if study["scale"]:
        view["mean"] = round(sum((i + 1) * s for i, s in enumerate(shares)), 1)
        view["high"] = sum(view["in_100"][-2:])
    return view


def _headline_view(study, found):
    clicks = found["shares"]
    chances = odds.click_chances(clicks)
    order = sorted(range(len(clicks)), key=lambda i: -chances[i])
    more = (clicks[order[0]] + 0.3) / (clicks[order[1]] + 0.3) - 1
    return {
        "in_100": _whole(chances), "clicks": [round(c, 1) for c in clicks], "top": order[0], "second": order[1], "more": round(100 * more),
        "chance": min(99, round(100 * chances[order[0]])), "clear": round(100 * chances[order[0]]) >= library.sure(study["project"]),
    }


def _whole(shares):
    """Shares as whole numbers that still add up to 100."""
    return seats(shares, 100)


def _price_view(study, found):
    asked, cost = study["prices"], study["cost"]
    curve = prices.fit(asked, found["shares"])(asked)
    return prices.best(asked, found["shares"], cost) | {
        "in_100": [round(100 * float(s)) for s in curve], "earn": [round(100 * float(s) * (p - cost), 2) for p, s in zip(asked, curve, strict=True)],
        "line": prices.line(asked, found["shares"], cost), "alike": found.get("alike"),
    }


VIEWS = {"price": _price_view, "headline": _headline_view, "question": _question_view}


def view(study):
    """The study with everything a page shows worked out: one entry in "crowds" for each audience that answered."""
    crowds = []
    for id_ in study["audiences"]:
        if found := study["results"].get(id_):
            shown = VIEWS[study["kind"]](study, found)
            crowds.append(shown | {k: found[k] for k in ("crowd", "why", "people", "asked")} | {"id": id_, "real": study.get("real", {}).get(id_)})
    return {k: v for k, v in study.items() if k != "results"} | {"crowds": crowds, "headline": headline(study, crowds)}


def headline(study, crowds):
    """The result in one line, or None before there is one."""
    if not crowds:
        return None
    first = crowds[0]
    if study["kind"] == "price":
        if len(crowds) > 1 and len({c["price"] for c in crowds}) > 1:
            return "Your audiences would pay different prices"
        if first["earns"] <= 0:
            return "No price here earns more than it costs"
        return f"Charge about {money(first['price'], study['currency'])}"
    if study.get("scale"):
        return f"{first['mean']} out of {len(study['choices'])} on average"
    if len(crowds) > 1 and len({c["top"] for c in crowds}) > 1:
        return "Your audiences disagree"
    top, second = study["choices"][first["top"]], study["choices"][first["second"]]
    if not first["clear"]:
        return f"“{proj.one_line(top, 40)}” and “{proj.one_line(second, 40)}” are too close to call"
    if study["kind"] == "headline":
        return f"Go with “{proj.one_line(top, 80)}”"
    return f"Most pick “{proj.one_line(top, 60)}”" if first["in_100"][first["top"]] > 50 else f"“{proj.one_line(top, 60)}” comes first"
