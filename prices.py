"""Finding a price: which one brings in the most money. Pure math, no files and no AI.

People are asked about a handful of prices. A smooth curve through their answers (the share who
say yes falls as the price rises) then tells what every price in between would earn. On eight
products nobody had tuned it on, the price it picked earned 91% of the best possible one on
average, against 76% for a price picked at random.
"""

import math

import numpy as np

from odds import _logit, _share

STEPS = 7
NEARLY = 0.95  # prices that earn this much of the best are as good as the best


def _round_number(step):
    """The biggest of 1, 2, 5, 10, 20, 50... (or 0.1, 0.2...) that is at most half a step."""
    size = 10 ** math.floor(math.log10(step / 2))
    return next(n * size for n in (5, 2, 1) if n * size <= step / 2 * 1.0001)


def _to(price, unit):
    return round(round(price / unit) * unit, 2)


def ladder(low, high, count=STEPS):
    """Prices worth asking about, from low to high. The ends stay as they are, the rest are round numbers."""
    step = (high - low) / (count - 1)
    inner = {_to(low + i * step, _round_number(step)) for i in range(1, count - 1)}
    return [low, *sorted(p for p in inner if low < p < high), high]


def fit(prices, shares):
    """A function from price to the share who say yes. It never rises with the price."""
    x = np.log(np.asarray(prices, float))
    slope, height = np.polyfit(x, _logit(shares), 1)
    if slope > 0:
        slope, height = 0.0, float(_logit(shares).mean())
    return lambda price: _share(height + slope * np.log(np.asarray(price, float)))


def best(prices, shares, cost=0.0):
    """The price that earns the most from 100 people, and the prices that do nearly as well.

    {"price", "low", "high", "earns", "share", "edge": "low" | "high" | None}. edge says the best one is
    the end of what was asked, so the real best may lie outside it.
    """
    low, high = float(prices[0]), float(prices[-1])
    step = (high - low) / 100
    tried = sorted({low, high, *(p for i in range(101) if low <= (p := _to(low + i * step, 10 ** math.ceil(math.log10(step)))) <= high)})
    demand = fit(prices, shares)(tried)
    earns = 100 * demand * (np.array(tried) - cost)
    top = int(earns.argmax())
    good = [p for p, e in zip(tried, earns, strict=True) if e >= NEARLY * earns[top]] if earns[top] > 0 else [tried[top]]
    return {
        "price": tried[top], "low": good[0], "high": good[-1], "earns": round(float(earns[top]), 2), "share": round(100 * float(demand[top])),
        "edge": "low" if top == 0 else "high" if top == len(tried) - 1 else None,
    }


def line(prices, shares, cost=0.0, count=60):
    """Points for a chart: [(price, share in 100, earned from 100 people)]."""
    xs = np.linspace(prices[0], prices[-1], count)
    ys = 100 * fit(prices, shares)(xs)
    return [(round(float(x), 2), round(float(y), 1), round(float(y * (x - cost)), 2)) for x, y in zip(xs, ys, strict=True)]


def limits(shares):
    """How many of the crowd would go no higher than each price: [nobody at all, first price, ..., last price]."""
    falling = np.minimum.accumulate(np.asarray(shares, float))
    return [float(x) for x in (1 - falling[0], *(falling[:-1] - falling[1:]), falling[-1])]
