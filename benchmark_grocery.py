"""Test Pretest's method against real shoppers (Twin-2K-500, CC BY 4.0).

Usage: python benchmark_grocery.py [first_person] [n_people]
Each real person saw 40 products with prices and said whether they would buy. We give the
AI only that person's basic facts and compare its scores with what they really answered.
Safe to stop and re-run: finished calls are kept in benchmark_data/.
"""

import random
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import project as proj
from llm import reaction_question
from run_experiment import METHOD, MODEL_ID, anchor_vectors, make_backends
from ssr import mean_intent, opening_sentence, score_response

DATA = Path(__file__).parent / "benchmark_data"
RESULTS = DATA / f"grocery_results_{METHOD}.json"
PER_PERSON = 10
WORKERS = 4
EMBED_BATCH = 50
NEAREST = 40


def system_prompt(facts):
    return (
        "You are taking part in a consumer research survey. Fully impersonate this person "
        "and answer exactly as they would, in their own voice.\n"
        f"Sex: {facts['sex']}. Age: {facts['age']}. US region: {facts['region']}. "
        f"Education: {facts['education']}. Marital status: {facts['marital']}. "
        f"Family income: {facts['income']}. People in household: {facts['household']}. "
        f"Employment: {facts['work']}.\n"
        "Reply briefly to any questions posed to you."
    )


def describe(item):
    return f"{item['product']}. Price: ${item['price']:.2f}"


def reaction_prompt(item):
    return (
        f"Suppose you are in a grocery store and you see this product: {describe(item)}\n"
        f"{reaction_question('buy')}"
    )


def pick_items(people):
    """Deal products out evenly, so each appears equally often across the panel."""
    rng = random.Random(7)
    names = sorted({item["product"] for item in people[0]["items"]})
    deck = []
    chosen = []
    for person in people:
        if len(deck) < PER_PERSON:
            deck = rng.sample(names, len(names))
        hand, deck = deck[:PER_PERSON], deck[PER_PERSON:]
        by_name = {item["product"]: item for item in person["items"]}
        chosen.append([by_name[name] for name in hand])
    return chosen


def collect(people, chosen, results):
    ask, embedder = make_backends()
    lock = threading.Lock()

    def answer(key, system, prompt):
        text = ask(system, prompt)
        with lock:
            results[key] = {"text": text}
            proj.write_json(RESULTS, results)
            print(len(results), flush=True)

    jobs = []
    for person, items in zip(people, chosen, strict=True):
        system = system_prompt(person["facts"])
        jobs += [(item_key(person, item), system, reaction_prompt(item)) for item in items]
    jobs = [job for job in jobs if job[0] not in results]
    with ThreadPoolExecutor(WORKERS) as pool:
        for future in [pool.submit(answer, *job) for job in jobs]:
            future.result()

    anchors = anchor_vectors(embedder)
    todo = [r for r in results.values() if "pmf" not in r]
    for start in range(0, len(todo), EMBED_BATCH):
        batch = todo[start : start + EMBED_BATCH]
        decisions = [opening_sentence(r["text"]) for r in batch]
        for record, vec in zip(batch, embedder.embed(decisions), strict=True):
            record["pmf"] = score_response(vec, anchors).tolist()
        proj.write_json(RESULTS, results)


def item_key(person, item):
    return f"{MODEL_ID}|{person['pid']}|{item['product']}|{item['price']}"


def auc(scores, bought):
    """Chance that a random 'yes' scores above a random 'no'. 0.5 is a coin flip."""
    scores, bought = np.asarray(scores, float), np.asarray(bought, bool)
    gaps = scores[bought][:, None] - scores[~bought][None, :]
    return float(np.mean((gaps > 0) + 0.5 * (gaps == 0)))


def crowd_rate(item, others):
    """Share of other real people who bought this product at the closest prices to this one."""
    answers = [i for p in others for i in p["items"] if i["product"] == item["product"]]
    nearest = sorted(answers, key=lambda i: abs(i["price"] - item["price"]))[:NEAREST]
    return float(np.mean([i["buy"] for i in nearest]))


def rows_for(people, chosen, results, others):
    rows = []
    for person, items in zip(people, chosen, strict=True):
        for item in items:
            record = results[item_key(person, item)]
            prices = [i["price"] for p in others for i in p["items"] if i["product"] == item["product"]]
            rows.append({
                "pid": person["pid"], "product": item["product"], "price": item["price"],
                "bought": item["buy"], "twice": item["buy_other_time"],
                "crowd": crowd_rate(item, others), "ssr": mean_intent(record["pmf"]),
                "cheapness": -item["price"] / float(np.median(prices)), "text": record["text"],
            })
    return rows


def interval(rows, metric, draws=1000):
    """95% range from resampling whole people, since one person's answers are related."""
    rng = np.random.default_rng(0)
    groups = {}
    for row in rows:
        groups.setdefault(row["pid"], []).append(row)
    groups = list(groups.values())
    values = [
        metric([r for g in rng.integers(len(groups), size=len(groups)) for r in groups[g]])
        for _ in range(draws)
    ]
    return np.percentile(values, [2.5, 97.5])


def report(rows):
    bought = np.array([r["bought"] for r in rows])
    print(f"\n{len(rows)} answers, real people said yes to {bought.mean():.0%}")
    twice = [r["twice"] for r in rows if None not in r["twice"]]
    print(f"Same real person asked twice agrees with themselves: {np.mean([a == b for a, b in twice]):.0%}")
    for name, cut in (("ssr", 3), ("cheapness", -1)):
        score = np.array([r[name] for r in rows])
        low, high = interval(rows, lambda rs, n=name: auc([r[n] for r in rs], [r["bought"] for r in rs]))
        print(
            f"{name:10} picks yes over no {auc(score, bought):.2f} ({low:.2f}-{high:.2f}) | "
            f"right {np.mean((score > cut) == bought):.0%} at cut {cut} | says yes {np.mean(score > cut):.0%} | "
            f"matches crowd {np.corrcoef(score, [r['crowd'] for r in rows])[0, 1]:.2f}"
        )


if __name__ == "__main__":
    first = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    population = proj.read_json(DATA / "grocery.json", [])
    panel = population[first : first + count]
    others = population[:first] + population[first + count :]
    hands = pick_items(panel)
    saved = proj.read_json(RESULTS, {})
    collect(panel, hands, saved)
    table = rows_for(panel, hands, saved, others)
    proj.write_json(DATA / f"grocery_rows_{METHOD}_{first}_{count}.json", table)
    report(table)
