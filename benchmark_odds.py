"""Are the ranges and chances in odds.py honest? Uses saved forecasts only, so it is free to run.

Usage: python benchmark_odds.py
STRETCH was fitted on the practice options; the check options never touched it. Then: does a
forecast help real visitors find the better headline sooner? (benchmark_headlines.py, practice)
"""

import json
from itertools import combinations

import numpy as np

import benchmark_headlines as headlines
from benchmark_share import DATA
from benchmark_winner import answers_by_option, load
from odds import chances, likely, sharpen, with_real_people
from run_experiment import FORECAST_ID


def forecast_and_truth(split):
    """[(product, forecast, real share)] for every option that was forecast."""
    real = answers_by_option(load(split))
    rows = []
    for key, share in json.loads((DATA / f"share_{split}.json").read_text()).items():
        model, product, price = key.split("|")
        if model == FORECAST_ID:
            rows.append((product, share, float(np.mean(real[product, float(price)]))))
    return rows


def show(name, rows):
    products = np.array([product for product, *_ in rows])
    said, real = np.array([[s, r] for _, s, r in rows]).T
    sharp = np.array([sharpen(s) for s in said])
    gain = 100 * (abs(said - real) - abs(sharp - real))
    by_product = np.array([gain[products == p].mean() for p in sorted(set(products))])
    draws = np.random.default_rng(0).choice(by_product, (5000, len(by_product))).mean(axis=1)
    ends = np.array([likely(s) for s in sharp])
    print(
        f"{name}: {len(rows)} options, off by {100 * abs(said - real).mean():.1f} points as the AI says it, "
        f"{100 * abs(sharp - real).mean():.1f} sharpened (gain {np.percentile(draws, 2.5):.1f} to {np.percentile(draws, 97.5):.1f}). "
        f"{np.mean((real >= ends[:, 0]) & (real <= ends[:, 1])):.0%} land in the likely range"
    )
    pairs = []
    for a, b in combinations(range(len(rows)), 2):
        if products[a] != products[b] and real[a] != real[b]:
            chance = chances([sharp[a], sharp[b]])[0]
            pairs.append((max(chance, 1 - chance), (real[a] > real[b]) == (chance > 0.5)))
    pairs = np.array(pairs)
    for low, high in ((0.5, 0.65), (0.65, 0.8), (0.8, 0.9), (0.9, 1.01)):
        here = pairs[(pairs[:, 0] >= low) & (pairs[:, 0] < high)]
        print(f"   said {here[:, 0].mean():.0%}, really won {here[:, 1].mean():.0%} ({len(here)} pairs)")
    named = pairs[pairs[:, 0] >= 0.8]
    print(f"   when a winner is named (80% or more), it is right {named[:, 1].mean():.0%} of the time")


def head_start(repeats=3):
    tests, result = headlines.run("practice")
    said = result["none"].mean(axis=2) / 1000
    real = np.array([[t["win_ctr"], t["lose_ctr"]] for t in tests])
    rng = np.random.default_rng(0)
    print(f"\nreal visitors on {len(tests)} headline tests: how often the better one leads")
    for saw in (50, 100, 300, 1000):
        alone, helped = [], []
        for _ in range(repeats):
            for yes, share in zip(rng.binomial(saw, real), said, strict=True):
                alone.append((yes[0] > yes[1]) + 0.5 * (yes[0] == yes[1]))
                helped.append(with_real_people([sharpen(s) for s in share], [(y, saw) for y in yes])["chances"][0] > 0.5)
        print(f"   {saw:>5} visitors each: {np.mean(alone):.0%} from the counts alone, {np.mean(helped):.0%} with the forecast")


if __name__ == "__main__":
    show("practice", forecast_and_truth("practice"))
    show("check", forecast_and_truth("check"))
    head_start()
