"""How close is Pretest's "X% would say yes" to what real shoppers did?

Usage: python benchmark_share.py practice|check
Runs the app's own forecast on a picture of each product and price, one call per picture.
Every real option was answered by about 60 people. Nothing here is fitted to the answers
being tested: the price rule's curve is learned on the practice group.
"""

import io
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import project as proj
from benchmark_winner import (
    accuracy,
    answers_by_option,
    clear_pairs,
    interval,
    load,
    tested_options,
    usual_prices,
)
from llm import forecast_share
from run_experiment import FORECAST_ID, make_forecaster

DATA = Path(__file__).parent / "benchmark_data"
AUDIENCE = "ordinary US adults, ages 18 to 80"
WORKERS = 5


def product_card(product, price):
    img = Image.new("RGB", (900, 360), "white")
    draw = ImageDraw.Draw(img)
    words, lines = product.split(), [""]
    for word in words:
        if len(lines[-1]) + len(word) > 44:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    draw.text((40, 40), "\n".join(lines), "black", ImageFont.load_default(34), spacing=12)
    draw.text((40, 270), f"${price:.2f}", "black", ImageFont.load_default(48))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def forecasts(split, options):
    path = DATA / f"share_{split}.json"
    saved = proj.read_json(path, {})
    ask = make_forecaster()
    keys = {o: f"{FORECAST_ID}|{o[0]}|{o[1]}" for o in options}
    todo = [o for o in options if keys[o] not in saved]
    with ThreadPoolExecutor(WORKERS) as pool:
        shares = pool.map(lambda o: forecast_share(ask, product_card(*o), "image/png", AUDIENCE, "buy"), todo)
        for option, share in zip(todo, shares, strict=True):
            saved[keys[option]] = share
            proj.write_json(path, saved)
    return {o: saved[keys[o]] for o in options}


def price_curve():
    """Real buy rate at each price, as a share of the usual price, averaged over practice products."""
    options = answers_by_option(load("practice"))
    usual = usual_prices(options)
    points = {}
    for (product, price), votes in options.items():
        points.setdefault(round(price / usual[product], 1), []).append(np.mean(votes))
    x = sorted(points)
    return x, [float(np.mean(points[r])) for r in x]


def panel_votes(split):
    """The previous method: the share of ten AI shoppers whose answer was rated above 3."""
    votes = {}
    for key, record in json.loads((DATA / f"panel_{split}_usual.json").read_text()).items():
        _, product, price = key.split("|")
        votes.setdefault((product, float(price)), []).append(record["rating"] > 3)
    return {o: float(np.mean(v)) for o, v in votes.items()}


def ten_people(options, tested, draws=200):
    """How far off you would be after asking ten real shoppers."""
    rng = np.random.default_rng(0)
    return float(np.mean([
        abs(np.mean(rng.choice(options[o], 10, replace=False)) - np.mean(options[o]))
        for o in tested for _ in range(draws)
    ]))


def show(name, scores, options, pairs):
    products = sorted({o[0] for o in scores})
    errors = np.array([np.mean([abs(s - np.mean(options[o])) for o, s in scores.items() if o[0] == p]) for p in products])
    rng = np.random.default_rng(0)
    low, high = np.percentile(errors[rng.integers(len(errors), size=(2000, len(errors)))].mean(axis=1), [2.5, 97.5])
    same = np.concatenate([(np.array(options[o]) == 1) == (s > 0.5) for o, s in scores.items()])
    wlow, whigh = interval(scores, pairs)
    print(
        f"{name:22} off by {100 * errors.mean():4.1f} points ({100 * low:.0f} to {100 * high:.0f})   "
        f"clear winner {accuracy(scores, pairs):.0%} ({wlow:.0%} to {whigh:.0%})   one person's choice {same.mean():.0%}"
    )


if __name__ == "__main__":
    split = sys.argv[1]
    if split not in ("practice", "check"):
        sys.exit("Use practice or check. The exam group stays locked.")
    options = answers_by_option(load(split))
    usual = usual_prices(options)
    tested = [(p, price) for p, prices in tested_options(options).items() for price in prices]
    pairs = clear_pairs({o: options[o] for o in tested})[0]["different products"]
    curve = price_curve()
    print(f"{split}: {len(usual)} products, {len(tested)} options, {sum(len(options[o]) for o in tested)} real answers")
    show("Pretest forecast", forecasts(split, tested), options, pairs)
    show("old AI panel votes", panel_votes(split), options, pairs)
    show("price rule", {o: float(np.interp(o[1] / usual[o[0]], *curve)) for o in tested}, options, pairs)
    print(f"{'ten real people':22} off by {100 * ten_people(options, tested):4.1f} points")
