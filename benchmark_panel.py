"""Ask a panel of AI people about several products per call, then have Claude rate each decision.

Every answer is cached in benchmark_data/panel_<name>.json, so a stopped run resumes.
"""

import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import project as proj
from benchmark_grocery import system_prompt
from llm import rate_sentences, reaction_question
from run_experiment import make_backends
from ssr import opening_sentence

DATA = Path(__file__).parent / "benchmark_data"
WORKERS = 4
RATE_BATCH = 50
RETRIES = 3


def batch_prompt(options, note):
    listing = "\n".join(
        f"{i}. {product}. Price: ${price:.2f}{note(product, price)}"
        for i, (product, price) in enumerate(options, 1)
    )
    return (
        f"Suppose you are in a grocery store and you see these products:\n{listing}\n\n"
        "Judge each product separately, as if it were the only one.\n"
        f"{reaction_question('buy')}\n"
        f"Reply with {len(options)} numbered answers, 1 to {len(options)}, each on its own line."
    )


def split_answers(text, count):
    """The numbered answers in order, or None when the reply does not have exactly `count`."""
    found = re.findall(r"^\W*(\d+)[.):]\**\s*(.+?)(?=^\W*\d+[.):]\**\s|\Z)", text, re.MULTILINE | re.DOTALL)
    if [int(number) for number, _ in found] != list(range(1, count + 1)):
        return None
    return [answer.replace("**", "").strip() for _, answer in found]


def run_panel(name, hands, note=lambda product, price: "", ask=None):
    """hands: [(person, [options])], one call each. Returns {(pid, product, price): score}."""
    path = DATA / f"panel_{name}.json"
    saved = proj.read_json(path, {})
    ask = ask or make_backends()[0]
    lock = threading.Lock()

    def call(person, options):
        for _ in range(RETRIES):
            answers = split_answers(ask(system_prompt(person["facts"]), batch_prompt(options, note)), len(options))
            if answers:
                break
        else:
            raise ValueError(f"person {person['pid']}: no usable reply in {RETRIES} tries")
        with lock:
            for (product, price), answer in zip(options, answers, strict=True):
                saved[f"{person['pid']}|{product}|{price}"] = {"text": answer}
            proj.write_json(path, saved)

    todo = [(p, o) for p, o in hands if any(f"{p['pid']}|{a}|{b}" not in saved for a, b in o)]
    with ThreadPoolExecutor(WORKERS) as pool:
        for future in [pool.submit(call, *hand) for hand in todo]:
            future.result()

    new = sorted({opening_sentence(r["text"]) for r in saved.values() if "rating" not in r})
    batches = [new[start : start + RATE_BATCH] for start in range(0, len(new), RATE_BATCH)]
    with ThreadPoolExecutor(WORKERS) as pool:
        rated = pool.map(lambda batch: rate_sentences(ask, batch), batches)
        ratings = {s: r for batch, scores in zip(batches, rated, strict=True) for s, r in zip(batch, scores, strict=True)}
    for record in saved.values():
        record.setdefault("rating", ratings.get(opening_sentence(record["text"])))
    proj.write_json(path, saved)
    return {
        (p["pid"], a, b): saved[f"{p['pid']}|{a}|{b}"]["rating"] for p, options in hands for a, b in options
    }


def option_scores(scores):
    """Average over the panel: {(product, price): mean score}."""
    by_option = {}
    for (_, product, price), score in scores.items():
        by_option.setdefault((product, price), []).append(score)
    return {option: float(np.mean(values)) for option, values in by_option.items()}
