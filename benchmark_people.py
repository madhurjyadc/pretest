"""How often does Pretest predict a real person's own buy / not buy decision?

Usage: python benchmark_people.py practice|check
Each AI shopper gets one real person's basic facts and the exact products and prices that
person saw. A rating above 3 counts as "buy"; exactly 3 counts as "not buy".
"""

import random
import sys

import numpy as np

from benchmark_panel import run_panel
from benchmark_winner import (
    answers_by_option,
    deal_hands,
    load,
    tested_options,
    usual_prices,
)

PEOPLE = {"practice": 20, "check": 40}
PER_CALL = 5


def fresh_people(split, crowd, options):
    """People whose facts were not already used by the winner test."""
    used = {person["pid"] for person, _ in deal_hands(crowd, tested_options(options))}
    left = sorted((p for p in crowd if p["pid"] not in used), key=lambda p: p["pid"])
    return random.Random(5).sample(left, PEOPLE[split])


def share(values, groups, draws=1000):
    """Average with a 95% range from resampling whole people."""
    rng = np.random.default_rng(0)
    rows = [np.flatnonzero(groups == g) for g in np.unique(groups)]
    means = [
        values[np.concatenate([rows[i] for i in rng.integers(len(rows), size=len(rows))])].mean()
        for _ in range(draws)
    ]
    low, high = np.percentile(means, [2.5, 97.5])
    return f"{values.mean():.1%} ({low:.0%} to {high:.0%})"


if __name__ == "__main__":
    split = sys.argv[1]
    crowd = load(split)
    options = answers_by_option(crowd)
    usual = usual_prices(options)
    hands, truth = [], {}
    for person in fresh_people(split, crowd, options):
        seen = [(product, price) for product, price, _ in person["items"] if price > 0]
        truth |= {(person["pid"], product, price): buy for product, price, buy in person["items"]}
        hands += [(person, seen[i : i + PER_CALL]) for i in range(0, len(seen), PER_CALL)]
    print(f"{split}: {len(hands)} calls", flush=True)
    ratings = run_panel(f"{split}_people", hands, lambda p, _: f" (usual shop price: ${usual[p]:.2f})")
    keys = list(ratings)
    pid = np.array([key[0] for key in keys])
    bought = np.array([truth[key] for key in keys]) == 1
    predicted = np.array([ratings[key] for key in keys]) > 3
    cheap = np.array([price < usual[product] for _, product, price in keys])
    print(f"{len(keys)} real decisions by {len(set(pid))} people. Real people bought {bought.mean():.0%}, Pretest predicts {predicted.mean():.0%}")
    print("Pretest same decision   ", share(predicted == bought, pid))
    print("price rule same decision", share(cheap == bought, pid))
    print("always 'not buy'        ", share(~bought, pid))
    print(f"when they bought: {(predicted[bought]).mean():.0%} right, when they did not: {(~predicted[~bought]).mean():.0%} right")
