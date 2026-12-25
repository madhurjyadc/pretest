"""Does the real crowd that comes with Pretest make the app's forecast closer?

Usage: python benchmark_known.py practice|check|exam [--final]
The same picture is forecast as before and again after seeing real answers about other products.
known_crowds.json holds practice products only, and a product never sees its own answers. The
exam group is for one last look at a finished version.
"""

import random
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import project as proj
from benchmark_share import AUDIENCE, DATA, WORKERS, forecasts, product_card
from benchmark_winner import (
    accuracy,
    answers_by_option,
    clear_pairs,
    interval,
    load,
    tested_options,
)
from llm import forecast_share
from odds import TAUGHT, sharpen
from run_experiment import make_forecaster


def taught(split, tested):
    """{option: the AI's own share} after seeing the practice products, in a new order each time."""
    path = DATA / f"share_memory_{split}.json"
    saved, ask = proj.read_json(path, {}), make_forecaster()
    practice = answers_by_option(load("practice"))
    grid = tested_options(practice)

    def call(option):
        others = [p for p in grid if p != option[0]]
        random.Random(f"{option[0]}{option[1]}").shuffle(others)
        past = [(f"{p}: ${x:.2f}", float(np.mean(practice[p, x]))) for p in others for x in grid[p]]
        return option, forecast_share(ask, product_card(*option), "image/png", AUDIENCE, "buy", past=past)

    with ThreadPoolExecutor(WORKERS) as pool:
        for option, share in pool.map(call, [o for o in tested if str(o) not in saved]):
            saved[str(option)] = share
            proj.write_json(path, saved)
    return {o: saved[str(o)] for o in tested}


if __name__ == "__main__":
    split = sys.argv[1]
    if split not in ("practice", "check", "exam") or (split == "exam" and "--final" not in sys.argv):
        sys.exit("Use practice or check. The exam group is locked: --final opens it, once.")
    options = answers_by_option(load(split))
    tested = [(p, x) for p, prices in tested_options(options).items() for x in prices]
    products = sorted({p for p, _ in tested})
    pairs = clear_pairs({o: options[o] for o in tested})[0]["different products"]
    real = np.array([np.mean(options[o]) for o in tested])
    count = np.array([len(options[o]) for o in tested])
    before, after = forecasts(split, tested), taught(split, tested)
    arms = {"before": {o: sharpen(before[o]) for o in tested}, "with real answers": {o: sharpen(after[o], TAUGHT) for o in tested}}
    draws = np.random.default_rng(0).integers(len(products), size=(5000, len(products)))
    misses = {}
    print(f"{split}: {len(products)} products, {len(tested)} options, {count.sum()} real answers")
    for name, shares in arms.items():
        off = 100 * np.abs(np.array([shares[o] for o in tested]) - real)
        misses[name] = np.array([off[[o[0] == p for o in tested]].mean() for p in products])
        low, high = interval(shares, pairs)
        print(
            f"{name:18} off by {off.mean():4.1f} points   within 10 points {np.mean(off <= 10):.0%}   "
            f"clear winner {accuracy(shares, pairs):.0%} ({low:.0%} to {high:.0%})"
        )
    gain = misses["before"] - misses["with real answers"]
    low, high = np.percentile(gain[draws].mean(axis=1), [2.5, 97.5])
    luck = 100 * np.sqrt(2 / np.pi * real * (1 - real) / (count - 1)).mean()
    print(f"gain {gain.mean():.1f} points ({low:.1f} to {high:.1f}). The survey's own luck is {luck:.1f} points, so nothing can beat that")
