"""Do real past results help Pretest forecast headline clicks? (Upworthy Research Archive)

Every test showed the same story and picture under different headlines to random visitors.
We keep its best and worst headline when the gap is clear. "examples" sees 100 past tests
with their real click rates, "none" does not. Two headlines of one story never share a call,
and past tests that look like a headline being forecast are removed.

Usage: python benchmark_headlines.py practice|check
"""

import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import project as proj
from llm import ClaudeCode

DATA = Path(__file__).parent / "benchmark_data" / "clicks"
CACHE = DATA / "headline_calls.json"
ARMS = ("none", "examples")
FOLDS, PAST, DECK, REPEATS, WORKERS, RETRIES = 5, 100, 30, 2, 4, 3
SYSTEM = (
    "You forecast how real people behave online. You are judged on how close your forecasts "
    "are to what actually happened."
)


def load(split):
    return json.loads((DATA / f"{split}.json").read_text())


def words(headline):
    return {w for w in re.findall(r"[a-z']+", headline.lower()) if len(w) > 3}


def alike(a, b):
    return len(a & b) > 0.4 * min(len(a), len(b)) if a and b else False


def past_tests(pool, headlines, rng):
    new = [words(h) for h in headlines]
    fresh = [t for t in pool if not any(alike(words(t[s]), n) for s in ("win", "lose") for n in new)]
    return rng.sample(fresh, PAST)


def prompt(headlines, past, rng):
    learn = ""
    if past:
        blocks = []
        for test in past:
            pair = [(test["win"], test["win_ctr"]), (test["lose"], test["lose_ctr"])]
            rng.shuffle(pair)
            blocks.append("\n".join(f"- {1000 * rate:.0f} of 1,000 clicked: {headline}" for headline, rate in pair))
        learn = (
            "Here are real past tests from this site. Each pair is one story shown under two headlines:\n\n"
            + "\n\n".join(blocks)
            + "\n\nFirst learn from these what this crowd clicks and what it scrolls past, especially where "
            "it surprises you. Then forecast the new headlines.\n\n"
        )
    listing = "\n".join(f"{i}. {h}" for i, h in enumerate(headlines, 1))
    return (
        "Visitors to a US general-interest news and stories site (2013 to 2015) were each shown one "
        "headline for a story, always with the same picture, and either clicked it or scrolled past. "
        f"On average about 13 of every 1,000 visitors clicked.\n\n{learn}"
        f"NEW HEADLINES, each from a different story:\n{listing}\n\n"
        "For each, forecast how many of 1,000 visitors clicked.\n"
        f"Reply with only {len(headlines)} lines, each like 7: 13.5 (line number, colon, clicks per 1,000)."
    )


def run(split):
    """{arm: forecasts per 1,000 as (tests, best/worst, repeats)}"""
    tests, practice = load(split), load("practice")
    order = list(range(len(tests)))
    random.Random(8).shuffle(order)
    saved, ask, jobs = proj.read_json(CACHE, {}), ClaudeCode("opus").ask, []
    for repeat in range(REPEATS):
        rng = random.Random(repeat)
        for fold in range(FOLDS):
            members = order[fold::FOLDS]
            pool = practice if split != "practice" else [practice[i] for i in order if i not in members]
            sides = [rng.random() < 0.5 for _ in members]
            for half in (0, 1):
                cards = [(i, "win" if side != bool(half) else "lose") for i, side in zip(members, sides, strict=True)]
                rng.shuffle(cards)
                for start in range(0, len(cards), DECK):
                    deck = cards[start : start + DECK]
                    headlines = [tests[i][side] for i, side in deck]
                    past = past_tests(pool, headlines, rng)
                    for arm in ARMS:
                        text = prompt(headlines, past if arm == "examples" else (), random.Random(start))
                        jobs.append((f"{split}|{arm}|{repeat}|{fold}|{half}|{start}", arm, repeat, deck, text))

    def call(job):
        key, _, _, deck, text = job
        for _ in range(RETRIES):
            found = re.findall(r"^\W*(\d+)\W*:\W*([\d.]+)", ask(SYSTEM, text), re.MULTILINE)
            if [int(n) for n, _ in found] == list(range(1, len(deck) + 1)):
                return key, [float(v) for _, v in found]
        raise ValueError(f"{key}: no usable reply in {RETRIES} tries")

    with ThreadPoolExecutor(WORKERS) as pool:
        for key, values in pool.map(call, [j for j in jobs if j[0] not in saved]):
            saved[key] = values
            proj.write_json(CACHE, saved)
    result = {arm: np.zeros((len(tests), 2, REPEATS)) for arm in ARMS}
    for key, arm, repeat, deck, _ in jobs:
        for (i, side), value in zip(deck, saved[key], strict=True):
            result[arm][i, int(side == "lose"), repeat] = value
    return tests, result


if __name__ == "__main__":
    split = sys.argv[1]
    if split not in ("practice", "check"):
        sys.exit("Use practice or check. The exam group stays locked.")
    tests, result = run(split)
    real = 1000 * np.array([[t["win_ctr"], t["lose_ctr"]] for t in tests])
    draws = np.random.default_rng(0).integers(len(tests), size=(2000, len(tests)))
    scores = {}
    for arm in ARMS:
        guess = result[arm].mean(axis=2)
        lead = guess[:, 0] - guess[:, 1]
        right = (lead > 0) + 0.5 * (lead == 0)
        miss = np.abs(guess - real).mean(axis=1)
        order = [np.corrcoef(np.log(guess[d].ravel() + 1), np.log(real[d].ravel() + 1))[0, 1] for d in draws]
        scores[arm] = right, miss, np.array(order)
        one = np.mean([(r[:, 0] > r[:, 1]) + 0.5 * (r[:, 0] == r[:, 1]) for r in np.moveaxis(result[arm], 2, 0)])
        print(
            f"{split} {arm:9} picks the winner {right.mean():.1%} (single call {one:.1%})   "
            f"off by {miss.mean():.1f} clicks per 1,000   match with real click rates {np.mean(order):.2f}   "
            f"average forecast {guess.mean():.1f}, real {real.mean():.1f}"
        )
    for name, at in (("winner", 0), ("miss", 1)):
        gain = scores["examples"][at] - scores["none"][at]
        low, high = np.percentile(gain[draws].mean(axis=1), [2.5, 97.5])
        print(f"examples minus none, {name}: {gain.mean():+.3f} ({low:+.3f} to {high:+.3f})")
    low, high = np.percentile(scores["examples"][2] - scores["none"][2], [2.5, 97.5])
    print(f"examples minus none, match: {low:+.3f} to {high:+.3f}")
