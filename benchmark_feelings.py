"""Do feelings plus our own formula beat asking the AI for a number? No real answers are shown to it.

The AI rates how strongly the audience feels about each thing, then odds-style math turns the
feelings into a share. The math is fitted on practice products and always scored on products
(or whole studies) it did not see. Many things share one call, so a round is about 13 calls.

Usage: python benchmark_feelings.py practice|check|weights
"""

import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import library
import project as proj
from benchmark_contexts import DECK, load, run, upper, words
from benchmark_share import AUDIENCE, product_card
from benchmark_winner import answers_by_option
from benchmark_winner import load as shoppers
from llm import ClaudeCode, price_feelings
from odds import _logit, _share, felt_view, sharpen
from run_experiment import FORECAST_ID

DATA = Path(__file__).parent / "benchmark_data"
CACHE = DATA / "feelings_calls.json"
FEELINGS = ("want", "need", "price pain", "doubt", "guilt", "habit")
SYSTEM = "You forecast how real people behave in surveys. You are judged on how close your percentages are to what actually happened."


def groceries(split):
    """[(product, price, the AI's forecast, real share)]"""
    real, rows = answers_by_option(shoppers(split)), []
    for key, share in json.loads((DATA / f"share_{split}.json").read_text()).items():
        model, product, price = key.split("|")
        if model == FORECAST_ID:
            rows.append((product, float(price), share, float(np.mean(real[product, float(price)]))))
    return rows


def feel_products(deck):
    listing = "\n".join(f"{i}. {product}, for ${price:.2f}" for i, (product, price) in enumerate(deck, 1))
    return (
        f"The crowd: {AUDIENCE}. Each was shown one of these at a time in an online survey and asked: would you buy it, yes or no?\n\n{listing}\n\n"
        "Put yourself in this crowd's place, one thing at a time. Most of them are not fans of any one product. For each, rate from 0 to 10 "
        "how strongly the crowd as a whole feels:\n"
        "want: the pull of having it. need: it solves something they have to buy anyway. price pain: how much this price stings next to "
        "what it normally costs. doubt: not trusting it or not knowing it. guilt: feeling it is bad for them or wasteful. "
        "habit: they already buy this kind of thing.\n"
        "Then the percent who really said yes.\n"
        f"Reply with only {len(deck)} lines, each like 7: 6, 4, 8, 2, 5, 3, 35 (number, colon, the six ratings in that order, the percent)."
    )


def judge_prices(deck):
    listing = "\n".join(f"{i}. {product}, for ${price:.2f}" for i, (product, price) in enumerate(deck, 1))
    return (
        f"The crowd: {AUDIENCE}. Each was shown one of these at a time in an online survey and asked: would you buy it, yes or no?\n\n{listing}\n\n"
        "For each, give four numbers:\nnormal price: what this usually costs in a US shop, in dollars. fair price: the most a typical member of this crowd would call fair, in dollars. "
        "buyers: percent of the crowd who would say yes if it cost its normal price. yes: percent who really said yes at the price shown.\n"
        f"Reply with only {len(deck)} lines, each like 7: 4.50, 5.00, 55, 35 (number, colon, the four numbers in that order, no dollar signs)."
    )


def feel_questions(deck):
    listing = "\n\n".join(f"{i}. {words(q)}\n   Answers: " + " | ".join(q["choices"]) for i, q in enumerate(deck, 1))
    return (
        f"The crowd: US adults on a paid online survey site (Prolific), 2025.\n\nQUESTIONS:\n\n{listing}\n\n"
        "People answer from a feeling first and a reason second. For each question, name in a few words the two or three moods this crowd "
        "splits into when they read it (such as proud, bored, wary, guilty, hopeful, indifferent), how big each mood is, and which answers "
        "each mood picks. Then add the moods up.\n"
        f"Reply with only {len(deck)} lines, each like 7: wary 50 low, hopeful 30 high, bored 20 middle = 10, 25, 65 "
        "(number, colon, the moods, an equals sign, then the percent who picked each answer in the order listed, adding up to 100)."
    )


def read(raw, sizes, after=":"):
    lines = dict(re.findall(r"^\W*(\d+)\W*:(.+)$", raw, re.MULTILINE))
    rows = [[float(v) for v in re.findall(r"\d+(?:\.\d+)?", lines.get(str(i), "").rsplit(after, 1)[-1])] for i in range(1, len(sizes) + 1)]
    if [len(r) for r in rows] != sizes:
        raise ValueError(f"wrong shape: {raw[:300]}")
    return rows


def ask_all(jobs):
    """jobs: [(key, prompt, sizes, separator)]. Saved as they land, so a second run is free."""
    saved, ask = proj.read_json(CACHE, {}), ClaudeCode("opus").ask

    def call(job):
        key, prompt, sizes, after = job
        for attempt in range(3):
            try:
                return key, read(ask(SYSTEM, prompt), sizes, after)
            except ValueError:
                if attempt == 2:
                    raise

    with ThreadPoolExecutor(4) as pool:
        for key, rows in pool.map(call, [j for j in jobs if j[0] not in saved]):
            saved[key] = rows
            proj.write_json(CACHE, saved)
    return [saved[j[0]] for j in jobs]


def ask_products(split, rows, name, prompt, size, seed):
    """{(product, price): numbers}. The prices of one product never share a call."""
    prices, decks = {}, []
    for product, price, *_ in rows:
        prices.setdefault(product, []).append(price)
    rng = random.Random(seed)
    for ps in prices.values():
        rng.shuffle(ps)
    for level in range(max(map(len, prices.values()))):
        deck = [(p, ps[level]) for p, ps in prices.items() if level < len(ps)]
        rng.shuffle(deck)
        decks.append(deck)
    found = ask_all([(f"{split}|{name}|{i}", prompt(d), [size] * len(d), ":") for i, d in enumerate(decks)])
    return {o: f for deck, rows in zip(decks, found, strict=True) for o, f in zip(deck, rows, strict=True)}


def measured(split):
    """(products, what the formula sees, today's forecast, real share), one row for each option."""
    rows = groceries(split)
    felt, priced = ask_products(split, rows, "products", feel_products, 7, 4), ask_products(split, rows, "usual", judge_prices, 4, 9)
    view = []
    for product, price, said, _ in rows:
        *feelings, direct = felt[product, price]
        normal, fair, buyers, yes = priced[product, price]
        both = 100 * _share((_logit(np.clip(direct / 100, 0.01, 0.99)) + _logit(np.clip(yes / 100, 0.01, 0.99))) / 2)
        view.append(felt_view(said, [*feelings, both, normal / price, fair / price, buyers]))
    return np.array([r[0] for r in rows]), np.array(view), np.array([r[2] for r in rows]), np.array([r[3] for r in rows])


def question_moods(split, questions):
    decks = []
    for study in dict.fromkeys(q["study"] for q in questions):
        mine = [i for i, q in enumerate(questions) if q["study"] == study]
        random.Random(study).shuffle(mine)
        decks += [mine[s : s + DECK] for s in range(0, len(mine), DECK)]
    found = ask_all([(f"{split}|questions|{d[0]}|{len(d)}", feel_questions([questions[i] for i in d]), [len(questions[i]["choices"]) for i in d], "=") for d in decks])
    shares = [None] * len(questions)
    for deck, rows in zip(decks, found, strict=True):
        for i, row in zip(deck, rows, strict=True):
            shares[i] = np.array(row) / sum(row)
    return shares


def ridge(x, y, strength):
    mean, scale = x.mean(axis=0), x.std(axis=0) + 1e-9
    z = (x - mean) / scale
    w = np.linalg.solve(z.T @ z + strength * np.eye(z.shape[1]), z.T @ (y - y.mean()))
    return lambda new: y.mean() + ((new - mean) / scale) @ w


def report(name, said, real):
    miss = 100 * np.abs(np.asarray(said) - np.asarray(real))
    print(f"   {name:44} accuracy {100 - miss.mean():.1f}%   within 10 points {np.mean(miss <= 10):.0%}   worst {miss.max():.0f}")


def one_by_one(split, each=4):
    """The formula's inputs asked the way the app does: one picture and nine everyday things. each: prices for every product."""
    saved, ask, seen, rows = proj.read_json(CACHE, {}), ClaudeCode("opus").ask, {}, []
    everything = groceries(split)
    for i, row in enumerate(everything):
        seen[row[0]] = seen.get(row[0], 0) + 1
        if each == 4 or (seen[row[0]] + len(seen)) % (4 // each) == 0:
            rows.append(i)

    def call(i):
        product, price = everything[i][:2]
        besides = [e for e in library.everyday() if not e.startswith(product)]
        for attempt in range(3):
            try:
                return price_feelings(ask, product_card(product, price), "image/png", AUDIENCE, besides)
            except ValueError:
                if attempt == 2:
                    raise

    key = {i: f"{split}|app2|{everything[i][0]}|{everything[i][1]}" for i in rows}
    todo = [i for i in rows if key[i] not in saved]
    with ThreadPoolExecutor(5) as pool:
        for i, numbers in zip(todo, pool.map(call, todo), strict=True):
            saved[key[i]] = numbers
            proj.write_json(CACHE, saved)
    view = []
    for i in rows:
        view.append(felt_view(everything[i][2], saved[key[i]]))
    return rows, np.array(view)


STRENGTH = 30  # fixed on practice


def fit(view, real):
    return ridge(view, _logit(np.clip(real, 0.02, 0.98)), STRENGTH)


def weights():
    """What odds.FELT holds: the formula fitted on all 40 products, asked both ways."""
    views, reals = [], []
    for split in ("practice", "check", "exam"):
        _, view, _, real = measured(split)
        views.append(view)
        reals.append(real)
        if split != "exam":
            rows, seen = one_by_one(split, 2 if split == "practice" else 4)
            views.append(seen)
            reals.append(real[rows])
    formula = fit(np.concatenate(views), np.concatenate(reals))
    start = float(formula(np.zeros(8)))
    return round(start, 3), [round(float(formula(row)) - start, 3) for row in np.eye(8)]


if __name__ == "__main__":
    split = sys.argv[1]
    if split == "weights":
        sys.exit(str(weights()))
    if split not in ("practice", "check", "exam") or (split == "exam" and "--final" not in sys.argv):
        sys.exit("Use practice or check. The exam is locked: add --final to open it, once.")
    questions, plain_arm = load(split), (("plain", "opus"),)
    with ThreadPoolExecutor(2) as both:
        a, b = both.submit(measured, split), both.submit(run, split, plain_arm)
        (products, view, said, real), plain = a.result(), b.result()[1]["plain opus"]
    moods = question_moods(split, questions) if split != "exam" else None  # did not help on check, so it stopped there
    print(f"{split} buying at a price: {len(real)} options, {len(set(products))} products")
    if split == "practice":
        out = np.zeros(len(real))
        for p in set(products):
            out[products == p] = _share(fit(view[products != p], real[products != p])(view[products == p]))
    else:
        _, known, _, answers = measured("practice")
        out = _share(fit(known, answers)(view))
    report("before: one forecast, sharpened", [sharpen(s) for s in said], real)
    report("feelings and price formula", out, real)
    if split != "exam":
        # The app's formula is fitted on both ways of asking.
        rows, seen = one_by_one(split, 2 if split == "practice" else 4)
        if split == "practice":
            both_ways, all_real, all_products = np.r_[view, seen], np.r_[real, real[rows]], np.r_[products, products[rows]]
            app = np.zeros(len(rows))
            for i, (row, v) in enumerate(zip(rows, seen, strict=True)):
                others = all_products != products[row]
                app[i] = _share(fit(both_ways[others], all_real[others])(v[None]))[0]
        else:
            before, shown = one_by_one("practice", 2)
            app = _share(fit(np.r_[known, shown], np.r_[answers, answers[before]])(seen))
        report(f"asked the app's way ({len(rows)} of them)", app, real[rows])
        report("   the same ones, before", [sharpen(s) for s in said[rows]], real[rows])
    again = np.random.default_rng(0).binomial(60, real, (400, len(real))) / 60
    print(f"   60 more real people would be within 10 points about {np.mean(np.abs(again - real) * 2**0.5 <= 0.1):.0%} of the time")
    for study in ("all", *dict.fromkeys(q["study"] for q in questions)):
        mine = [i for i, q in enumerate(questions) if study in ("all", q["study"])]
        print(f"{split} questions, {study}: {len(mine)}")
        top = [upper(questions[i], questions[i]["real"]) for i in mine]
        report("before: one forecast", [upper(questions[i], plain[i]) for i in mine], top)
        if moods:
            report("averaged with moods", [upper(questions[i], (plain[i] + moods[i]) / 2) for i in mine], top)
