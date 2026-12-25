"""How close are crowd forecasts in many kinds of decisions? (Twin-2K-500 mega-study)

Real answers of US adults to questions on money, jobs, trust, news, fees, products and habits.
Studies are split whole, so nothing from an unseen study helps. "plain" sees only the question,
"examples" also sees real answers from other practice studies.

Usage: python benchmark_contexts.py practice|check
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

DATA = Path(__file__).parent / "benchmark_data" / "contexts"
CACHE = DATA / "calls.json"
ARMS = (("plain", "opus"), ("examples", "opus"), ("examples", "sonnet"))
DECK, PER_STUDY, REPEATS, WORKERS, RETRIES = 10, 8, 1, 4, 3
SYSTEM = (
    "You forecast how real people answer surveys. You are judged on how close your percentages "
    "are to what actually happened."
)
CROWD = "US adults on a paid online survey site (Prolific), 2025"


def load(split):
    return json.loads((DATA / f"{split}.json").read_text())


def describe(q):
    return " ".join(t for t in (q["context"], q["text"]) if t) + "\n   Answers: " + " | ".join(q["choices"])


def prompt(questions, past):
    learn = ""
    if past:
        learn = (
            "Here is how this kind of crowd really answered other questions:\n\n"
            + "\n\n".join(
                f"- {describe(q)}\n   Really: " + " | ".join(f"{100 * p:.0f}%" for p in q["real"]) for q in past
            )
            + "\n\nFirst learn from these how such a crowd spreads over the answers, where it bunches up and "
            "where it surprises you. Then forecast the new questions.\n\n"
        )
    listing = "\n\n".join(f"{i}. {describe(q)}" for i, q in enumerate(questions, 1))
    return (
        f"The crowd: {CROWD}.\n\n{learn}NEW QUESTIONS:\n\n{listing}\n\n"
        "For each, forecast what percent of the crowd picked each answer, in the order listed, adding up to 100.\n"
        f"Reply with only {len(questions)} lines, each like 7: 10, 25, 65 (question number, colon, percents)."
    )


def read(raw, questions):
    lines = dict(re.findall(r"^\W*(\d+)\W*:\s*(.+)$", raw, re.MULTILINE))
    shares = []
    for i, q in enumerate(questions, 1):
        values = [float(v) for v in re.findall(r"\d+(?:\.\d+)?", lines.get(str(i), ""))]
        if len(values) != len(q["choices"]) or not 90 < sum(values) < 110:
            return None
        shares.append([v / sum(values) for v in values])
    return shares


def run(split):
    """{arm: [forecast shares per question]}"""
    questions, practice = load(split), load("practice")
    saved, jobs = proj.read_json(CACHE, {}), []
    for study in dict.fromkeys(q["study"] for q in questions):
        for repeat in range(REPEATS):
            rng = random.Random(f"{study}{repeat}")
            mine = [i for i, q in enumerate(questions) if q["study"] == study]
            rng.shuffle(mine)
            past = []
            for other in dict.fromkeys(q["study"] for q in practice if q["study"] != study):
                pool = [q for q in practice if q["study"] == other]
                past += rng.sample(pool, min(PER_STUDY, len(pool)))
            for start in range(0, len(mine), DECK):
                deck = mine[start : start + DECK]
                for arm, model in ARMS:
                    text = prompt([questions[i] for i in deck], past if arm == "examples" else ())
                    jobs.append((f"{split}|{arm}|{model}|{study}|{repeat}|{start}", (arm, model), deck, text))

    def call(job):
        key, (_, model), deck, text = job
        for _ in range(RETRIES):
            shares = read(ClaudeCode(model).ask(SYSTEM, text), [questions[i] for i in deck])
            if shares:
                return key, shares
        raise ValueError(f"{key}: no usable reply in {RETRIES} tries")

    with ThreadPoolExecutor(WORKERS) as pool:
        for key, shares in pool.map(call, [j for j in jobs if j[0] not in saved]):
            saved[key] = shares
            proj.write_json(CACHE, saved)
    result = {arm: [[] for _ in questions] for arm in ARMS}
    for key, arm, deck, _ in jobs:
        for i, shares in zip(deck, saved[key], strict=True):
            result[arm][i].append(shares)
    return questions, {" ".join(a): [np.mean(s, axis=0) for s in shares] for a, shares in result.items()}


def upper(q, shares):
    """The share a team would read off: the top half of a scale, or the first of the named answers."""
    k = len(shares)
    if k < 4:
        return shares[0]
    return sum(shares[k - k // 2 :]) + (shares[k // 2] / 2 if k % 2 else 0)


def scores(questions, forecasts):
    """Per question: points off on the headline share, points off per answer, top answer right."""
    rows = []
    for q, f in zip(questions, forecasts, strict=True):
        real = np.array(q["real"])
        rows.append((
            100 * abs(upper(q, f) - upper(q, real)),
            100 * np.abs(f - real).mean(),
            100 * float(real[int(np.argmax(f))] >= real.max() - 0.02),
        ))
    return np.array(rows)


if __name__ == "__main__":
    split = sys.argv[1]
    if split not in ("practice", "check"):
        sys.exit("Use practice or check.")
    questions, result = run(split)
    result["mix of both models"] = [
        (a + b) / 2 for a, b in zip(result["examples opus"], result["examples sonnet"], strict=True)
    ]
    rng = np.random.default_rng(0)
    result["(a second survey this size)"] = [rng.multinomial(q["n"], q["real"]) / q["n"] for q in questions]
    result["(always even split)"] = [np.full(len(q["real"]), 1 / len(q["real"])) for q in questions]
    studies = list(dict.fromkeys(q["study"] for q in questions))
    print(f"{split}: {len(questions)} questions from {len(studies)} studies; every study counts the same")
    for name, forecasts in result.items():
        rows = scores(questions, forecasts)
        each = np.array([rows[[q["study"] == s for q in questions]].mean(axis=0) for s in studies])
        share, answer, top = each.mean(axis=0)
        print(f"{name:28} headline share off by {share:4.1f}   each answer off by {answer:4.1f}   top answer right {top:3.0f}%"
              + "   | " + " ".join(f"{s[:9]} {v:.0f}" for s, v in zip(studies, each[:, 0], strict=True)))
