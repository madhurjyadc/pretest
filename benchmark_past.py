"""Does the app's forecast get closer when it has seen real results on other things?

Usage: python benchmark_past.py
Practice products only. Each picture is forecast as usual and again with real results of ten
other practice products, which is what a project with ten shipped ideas would have.
"""

import random
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import project as proj
from benchmark_share import AUDIENCE, DATA, WORKERS, product_card
from benchmark_winner import answers_by_option, load
from llm import forecast_share
from run_experiment import FORECAST_ID, make_forecaster

SEEN, PRICES = 10, 2


def main():
    options, rng = answers_by_option(load("practice")), random.Random(7)
    products = sorted({product for product, _ in options})
    new = [o for p in products for o in rng.sample(sorted(o for o in options if o[0] == p), PRICES)]
    path = DATA / "share_past.json"
    saved, ask, jobs = proj.read_json(path, {}), make_forecaster(), []
    for option in new:
        # One result each from ten other products, never this one at another price.
        others = [rng.choice(sorted(o for o in options if o[0] == p)) for p in rng.sample([p for p in products if p != option[0]], SEEN)]
        past = [(f"{product}, ${price:.2f}", float(np.mean(options[product, price]))) for product, price in others]
        jobs += [(option, shown) for shown in ((), past) if f"{FORECAST_ID}|{len(shown)}|{option}" not in saved]
    with ThreadPoolExecutor(WORKERS) as pool:
        shares = pool.map(lambda j: forecast_share(ask, product_card(*j[0]), "image/png", AUDIENCE, "buy", past=j[1]), jobs)
        for (option, shown), share in zip(jobs, shares, strict=True):
            saved[f"{FORECAST_ID}|{len(shown)}|{option}"] = share
            proj.write_json(path, saved)
    real = np.array([np.mean(options[o]) for o in new])
    misses = {}
    for shown in (0, SEEN):
        said = np.array([saved[f"{FORECAST_ID}|{shown}|{o}"] for o in new])
        misses[shown] = 100 * np.abs(said - real)
        print(f"{shown:>2} past results: off by {misses[shown].mean():.1f} points, leaning {100 * (said - real).mean():+.1f}")
    gain = misses[0] - misses[SEEN]
    draws = np.random.default_rng(0).choice(gain, (5000, len(gain))).mean(axis=1)
    print(f"gain {gain.mean():.1f} points, likely between {np.percentile(draws, 2.5):.1f} and {np.percentile(draws, 97.5):.1f}, {len(new)} options")


if __name__ == "__main__":
    main()
