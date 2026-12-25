"""Does knowing a person's past choices beat describing them? (Twin-2K-500, CC BY 4.0)

Ten real choices per person are the history, ten other products are the questions. Arms:
facts (who they are), own (facts + their choices), swapped (facts + a stranger's choices).
The same people answered every question again later, which shows how far anyone can get.
"check" tests the frozen surprise maths in ssr.py on new people and products they never saw.

Usage: python benchmark_history.py practice|check
"""

import json
import random
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import project as proj
from benchmark_winner import answers_by_option, load, usual_prices
from llm import ClaudeCode
from ssr import learn_from_surprises

DATA = Path(__file__).parent / "benchmark_data"
MODEL = "opus"
ARMS = ("facts", "own", "swapped")
GROUP = 6
WORKERS = 4
RETRIES = 3
SYSTEM = (
    "You forecast what individual people decide. You are judged on how close your "
    "probabilities are to what each person actually did."
)


def groups(split):
    """[(people, history products, question products)]. A group shares one product split."""
    members = {p["pid"] for p in load(split)}
    products = json.loads((DATA / "winner_split.json").read_text())["products"]
    people = [p for p in json.loads((DATA / "grocery.json").read_text()) if p["pid"] in members]
    people.sort(key=lambda p: p["pid"])
    rng = random.Random(3)
    rng.shuffle(people)
    result = []
    for start in range(0, len(people), GROUP):
        names = rng.sample(products["practice"], len(products["practice"]))
        questions = names[10:] if split == "practice" else products[split]
        result.append((people[start : start + GROUP], names[:10], questions))
    return result


def shown(person, names):
    by_name = {item["product"]: item for item in person["items"]}
    return [by_name[name] for name in names if by_name[name]["price"] > 0]


def prompt(arm, people, history, questions, usual):
    def line(item):
        return f"{item['product']}, ${item['price']:.2f} (usual price ${usual[item['product']]:.2f})"

    blocks, number = [], 0
    for i, person in enumerate(people):
        block = f"PERSON {i + 1}\n" + ", ".join(f"{k}: {v}" for k, v in person["facts"].items())
        if arm != "facts":
            source = person if arm == "own" else people[(i + 1) % len(people)]
            block += "\nWhat this person decided earlier:\n" + "\n".join(
                f"- {'BOUGHT' if item['buy'] else 'did not buy'}: {line(item)}" for item in shown(source, history)
            )
        block += "\nForecast:\n"
        for item in shown(person, questions):
            number += 1
            block += f"{number}. {line(item)}\n"
        blocks.append(block)
    learn = (
        "" if arm == "facts" else
        "First read each person's earlier decisions: how easily they say yes, how much price "
        "moves them, and what their home needs. Then forecast from that person's own pattern. "
    )
    return number, (
        "US adults took an online survey. For each grocery product and price they answered: "
        "would you buy it, yes or no?\n\n" + "\n".join(blocks) + f"\n{learn}"
        "For every numbered line, give the chance from 0 to 100 that this person said yes.\n"
        f"Reply with only {number} lines, each like 7: 35 (line number, colon, chance)."
    )


def collect(name, work, usual, arms):
    cache = DATA / f"history_{name}.json"
    saved, lock, ask = proj.read_json(cache, {}), threading.Lock(), ClaudeCode(MODEL).ask

    def call(arm, index):
        key = f"{arm}|{index}"
        if key in saved:
            return
        count, text = prompt(arm, *work[index], usual)
        for _ in range(RETRIES):
            found = re.findall(r"^\W*(\d+)\W*:\W*([\d.]+)", ask(SYSTEM, text), re.MULTILINE)
            if [int(n) for n, _ in found] == list(range(1, count + 1)):
                break
        else:
            raise ValueError(f"{key}: no usable reply in {RETRIES} tries")
        with lock:
            saved[key] = [float(chance) / 100 for _, chance in found]
            proj.write_json(cache, saved)

    with ThreadPoolExecutor(WORKERS) as pool:
        for future in [pool.submit(call, arm, i) for i in range(len(work)) for arm in arms]:
            future.result()
    return {arm: np.array([c for i in range(len(work)) for c in saved[f"{arm}|{i}"]]) for arm in arms}


def decisions(work, usual, history):
    """One row per decision: person, price against usual, bought, bought when asked again."""
    return np.array([
        (int(p["pid"]), item["price"] / usual[item["product"]] - 1, item["buy"], item["buy_other_time"][0])
        for people, past, questions in work for p in people for item in shown(p, past if history else questions)
    ]).T


if __name__ == "__main__":
    split = sys.argv[1]
    if split not in ("practice", "check"):
        sys.exit("Use practice or check. The exam group stays locked.")
    usual = usual_prices(answers_by_option(load("practice"))) | usual_prices(answers_by_option(load(split)))
    work = groups(split)
    blind = [(people, questions, past) for people, past, questions in work]
    chances = collect(split, work, usual, ARMS if split == "practice" else ("facts",))
    before = collect(f"{split}_blind", blind, usual, ("facts",))["facts"]
    past_pid, past_price, past_yes, _ = decisions(work, usual, history=True)
    pid, price, truth, again = decisions(work, usual, history=False)
    everyone = np.unique(pid)
    learned = np.zeros(len(pid))
    for person in everyone:
        old, new = past_pid == person, pid == person
        learned[new] = learn_from_surprises(before[old], past_price[old], past_yes[old], chances["facts"][new], price[new])
    chances["surprise maths"] = learned
    chances["price rule"] = (price < 0).astype(float)

    limit = np.mean(truth == again)
    rng = np.random.default_rng(0)
    draws = [np.concatenate([np.flatnonzero(pid == p) for p in rng.choice(everyone, len(everyone))]) for _ in range(1000)]
    right = {name: ((c > 0.5) == (truth == 1)).astype(float) for name, c in chances.items()}

    def spread(values):
        return np.std([values[pid == p].mean() for p in everyone])

    print(f"{split}: {len(everyone)} people, {len(pid)} real decisions, {truth.mean():.0%} yes, people differ by {spread(truth):.2f}")
    print(f"the same person asked again: {limit:.1%}")
    for name, chance in chances.items():
        gain = right[name] - right["facts"]
        low, high = np.percentile([gain[d].mean() for d in draws], [2.5, 97.5])
        print(
            f"{name:15} same choice {right[name].mean():.1%}   of the human limit {right[name].mean() / limit:.0%}   "
            f"against facts {gain.mean():+.1%} ({low:+.1%} to {high:+.1%})   chance error {np.mean((chance - truth) ** 2):.3f}   "
            f"says yes {chance.mean():.0%}   people differ by {spread(chance):.2f}"
        )
