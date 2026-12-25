"""Does showing the AI how real crowds behaved before make its crowd forecast better?

"examples" sees real results for other products, "none" does not. A product is never among
its own examples: practice uses four folds, check learns from practice products only.
"typical miss" has the survey's own sampling noise taken out.

Usage: python benchmark_crowd.py practice|check
"""

import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import project as proj
from benchmark_share import AUDIENCE, forecasts
from benchmark_winner import answers_by_option, load, tested_options, usual_prices
from llm import ClaudeCode, forecast_crowd

CACHE = Path(__file__).parent / "benchmark_data" / "crowd_shares.json"
QUESTION = "For one grocery product at one price, each person answered: would you buy it, yes or no?"
REPEATS = 3
WORKERS = 4


def as_options(names, answers):
    usual, grid = usual_prices(answers), tested_options(answers)
    return [
        (f"{n} (usual price ${usual[n]:.2f})", [(f"at ${x:.2f}", float(np.mean(answers[n, x]))) for x in grid[n]])
        for n in names
    ]


def run(split, answers):
    """{arm: {product: [share at each price]}}, averaged over REPEATS calls."""
    practice = answers_by_option(load("practice"))
    if split == "practice":
        names = list(tested_options(practice))
        random.Random(4).shuffle(names)
        folds = [([n for n in names if n not in names[i::4]], names[i::4]) for i in range(4)]
    else:
        folds = [(list(tested_options(practice)), list(tested_options(answers)))]
    saved, ask = proj.read_json(CACHE, {}), ClaudeCode("opus").ask

    def call(job):
        arm, fold, seed = job
        rng, (known, new) = random.Random(seed), folds[fold]
        known, new = rng.sample(known, len(known)), rng.sample(new, len(new))
        past = as_options(known, practice) if arm == "examples" else ()
        shares = forecast_crowd(ask, AUDIENCE, QUESTION, as_options(new, answers), past)
        return job, {n: shares[4 * i : 4 * i + 4] for i, n in enumerate(new)}

    jobs = [(arm, fold, seed) for arm in ("none", "examples") for fold in range(len(folds)) for seed in range(REPEATS)]
    with ThreadPoolExecutor(WORKERS) as pool:
        for job, shares in pool.map(call, [j for j in jobs if f"{split}|{j}" not in saved]):
            saved[f"{split}|{job}"] = shares
            proj.write_json(CACHE, saved)
    return {
        arm: {n: np.mean([saved[f"{split}|{(arm, f, s)}"][n] for s in range(REPEATS)], axis=0)
              for f, (_, new) in enumerate(folds) for n in new}
        for arm in ("none", "examples")
    }


if __name__ == "__main__":
    split = sys.argv[1]
    if split not in ("practice", "check"):
        sys.exit("Use practice or check. The exam group stays locked.")
    answers = answers_by_option(load(split))
    grid = tested_options(answers)
    names = list(grid)
    real = np.array([[np.mean(answers[n, x]) for x in grid[n]] for n in names])
    count = np.array([[len(answers[n, x]) for x in grid[n]] for n in names])
    noise = real * (1 - real) / (count - 1)
    single = forecasts(split, [(n, x) for n in names for x in grid[n]])
    results = {"one page at a time": np.array([[single[n, x] for x in grid[n]] for n in names])}
    results |= {arm: np.array([shares[n] for n in names]) for arm, shares in run(split, answers).items()}
    rng = np.random.default_rng(0)
    draws = rng.integers(len(names), size=(3000, len(names)))
    print(f"{split}: {len(names)} products at 4 prices, about {count.mean():.0f} real answers each")
    for name, shares in results.items():
        error = ((shares - real) ** 2 - noise).mean(axis=1)
        low, high = np.percentile(np.sqrt(np.maximum(error[draws].mean(axis=1), 0)), [2.5, 97.5])
        order = np.corrcoef(shares.ravel(), real.ravel())[0, 1] / np.sqrt(1 - noise.mean() / real.var())
        people = (real * (1 - real)).mean() / error.mean()
        print(
            f"{name:19} typical miss {100 * np.sqrt(error.mean()):4.1f} points ({100 * low:.0f} to {100 * high:.0f})   "
            f"same ordering {order:.0%} of the human limit   as good as asking {people:.0f} people"
        )
