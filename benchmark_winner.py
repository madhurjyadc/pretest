"""Can Pretest pick the option real people clearly prefer? (Twin-2K-500, CC BY 4.0)

An option is a product at a price. A pair is clear when real buy rates differ by at least
MIN_GAP and by Z standard errors. People and products are split into practice, check and
exam groups (benchmark_data/winner_*.json); open the exam group once, at the very end.

Usage: python benchmark_winner.py practice|check|exam [--ai] [--final]
"""

import itertools
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from benchmark_panel import option_scores, run_panel

DATA = Path(__file__).parent / "benchmark_data"
MIN_GAP = 0.15
Z = 2.58
LEVELS = (2, 4, 6, 8)
PANEL = 10


def load(split):
    return json.loads((DATA / f"winner_{split}.json").read_text())


def answers_by_option(people):
    """{(product, price): [0/1 answers]}. $0.00 is left out: it reads as a glitch."""
    options = defaultdict(list)
    for person in people:
        for product, price, buy in person["items"]:
            if price > 0:
                options[product, price].append(buy)
    return options


def usual_prices(options):
    """The study priced each product evenly from $0 to twice its shop price."""
    top = defaultdict(float)
    for product, price in options:
        top[product] = max(top[product], price)
    return {product: price / 2 for product, price in top.items()}


def clear_pairs(options):
    """[(winner, loser)] split into same-product and different-product pairs, plus the share clear."""
    pairs = {"same product": [], "different products": []}
    total = dict.fromkeys(pairs, 0)
    for a, b in itertools.combinations(sorted(options), 2):
        kind = "same product" if a[0] == b[0] else "different products"
        total[kind] += 1
        pa, pb = np.mean(options[a]), np.mean(options[b])
        spread = np.sqrt(pa * (1 - pa) / len(options[a]) + pb * (1 - pb) / len(options[b]))
        if abs(pa - pb) >= max(MIN_GAP, Z * spread):
            pairs[kind].append((a, b) if pa > pb else (b, a))
    return pairs, {kind: len(pairs[kind]) / total[kind] for kind in pairs}


def accuracy(scores, pairs):
    """Share of pairs where the real winner scores higher. A tie counts as half."""
    known = [(scores[w], scores[x]) for w, x in pairs if w in scores and x in scores]
    return float(np.mean([(w > x) + 0.5 * (w == x) for w, x in known])) if known else float("nan")


def human_limit(people, panel, draws=30):
    """Real people predicting other real people: truth from one half, a small panel from the other."""
    rng = np.random.default_rng(0)
    results = defaultdict(list)
    for _ in range(draws):
        order = rng.permutation(len(people))
        half = len(people) // 2
        truth = answers_by_option([people[i] for i in order[:half]])
        other = answers_by_option([people[i] for i in order[half:]])
        scores = {
            option: np.mean(rng.choice(votes, min(panel, len(votes)), replace=False))
            for option, votes in other.items()
        }
        for kind, pairs in clear_pairs(truth)[0].items():
            results[kind].append(accuracy(scores, pairs))
    return {kind: float(np.mean(values)) for kind, values in results.items()}


def tested_options(options):
    """Four prices per product: 40%, 80%, 120% and 160% of the usual shop price."""
    usual = usual_prices(options)
    grid = {p: sorted({price for name, price in options if name == p}) for p in usual}
    return {p: [grid[p][level - 1] for level in LEVELS] for p in sorted(usual)}


def deal_hands(people, grid, seed=11):
    """One call per person, a few different products each. Every option gets PANEL people."""
    rng = random.Random(seed)
    people = sorted(people, key=lambda p: p["pid"])
    rng.shuffle(people)
    products = list(grid)
    size = 5 if len(products) % 5 == 0 else 4
    hands = []
    for round_ in range(PANEL):
        for shift in range(len(LEVELS)):
            order = products[:]
            rng.shuffle(order)
            deck = [(p, grid[p][(products.index(p) + shift + round_) % len(LEVELS)]) for p in order]
            for start in range(0, len(deck), size):
                hands.append((people[len(hands)], deck[start : start + size]))
    return hands


def interval(scores, pairs, minus=None, draws=1000):
    """95% range from resampling products, because pairs that share a product are related."""
    rng = np.random.default_rng(0)
    products = sorted({option[0] for pair in pairs for option in pair})
    first, second = (np.array([products.index(pair[side][0]) for pair in pairs]) for side in (0, 1))
    right = np.array([accuracy(scores, [pair]) - (accuracy(minus, [pair]) if minus else 0) for pair in pairs])
    values = []
    for _ in range(draws):
        count = np.bincount(rng.integers(len(products), size=len(products)), minlength=len(products))
        weight = count[first] * count[second]
        if weight.sum():
            values.append(np.average(right, weights=weight))
    return np.percentile(values, [2.5, 97.5])


def ai_test(split, people, options):
    usual = usual_prices(options)
    grid = tested_options(options)
    scores = option_scores(
        run_panel(f"{split}_usual", deal_hands(people, grid), lambda p, _: f" (usual shop price: ${usual[p]:.2f})")
    )
    pairs = clear_pairs({o: options[o] for o in scores})[0]["different products"]
    price_rule = {o: -o[1] / usual[o[0]] for o in scores}
    print(f"\n{split}: {len(grid)} products, {len(scores)} options, {len(pairs)} clear pairs of different products")
    for name, values in (("Pretest", scores), ("price rule", price_rule)):
        low, high = interval(values, pairs)
        print(f"{name:11} picks the winner {accuracy(values, pairs):.1%} ({low:.0%} to {high:.0%})")
    low, high = interval(scores, pairs, minus=price_rule)
    print(f"Pretest minus price rule: {low:+.0%} to {high:+.0%}")


if __name__ == "__main__":
    split = sys.argv[1] if len(sys.argv) > 1 else "practice"
    if split == "exam" and "--final" not in sys.argv:
        sys.exit("The exam group is locked. Add --final to open it, once.")
    crowd = load(split)
    options = answers_by_option(crowd)
    if "--ai" in sys.argv:
        ai_test(split, crowd, options)
        sys.exit()
    usual = usual_prices(options)
    pairs, share = clear_pairs(options)
    print(f"{split}: {len(crowd)} people, {len(options)} options, about {np.mean([len(v) for v in options.values()]):.0f} answers each")
    print("clear pairs:", {k: f"{len(v)} ({share[k]:.0%})" for k, v in pairs.items()})
    rules = {
        "cheaper vs usual price": {o: -o[1] / usual[o[0]] for o in options},
        "lower price in dollars": {o: -o[1] for o in options},
    }
    for name, scores in rules.items():
        print(f"{name:24}", {k: f"{accuracy(scores, v):.0%}" for k, v in pairs.items()})
    for panel in (1, 5, 10, 20, 1000):
        print(f"{min(panel, 999):>4} real people          ", {k: f"{v:.0%}" for k, v in human_limit(crowd, panel).items()})
