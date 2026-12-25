"""What a forecast is worth: honest numbers, likely ranges and chances of winning.

Pure math, no files and no AI. A real share is thought of as the forecast plus a miss, both on
the log-odds scale, where 2% and 4% are as far apart as 50% and 67% and nothing passes 0 or 100%.
"""

from statistics import NormalDist

import numpy as np

# AI forecasts are timid: they stay too close to the middle. Fitted on the 80 practice options
# only. On 32 options it had never seen, it cut the average miss from 10.5 to 8.2 points.
STRETCH = 1.45
# A forecast that has seen real answers to the same kind of question is hardly timid any more.
# Fitted on practice too; on the unseen options it took the miss from 8.3 to 7.3 points.
TAUGHT = 1.1
# How far real shares land from the stretched forecast. The best fit was 0.5 on practice and 0.6
# on unseen options; a little wider keeps the chances below honest. Check with benchmark_odds.py.
SPREAD = 0.7
# Saying yes is not doing it, so next to real visitors the forecast counts with twice the spread.
# On 300 headline tests with 50 visitors each: right 69% without the forecast, 82% like this,
# and unlike a stronger head start it never settles a test on a handful of visitors.
DOUBT = 2
# Answers to a question land closer than yes or no to a price does. On 47 unseen questions this
# spread held the real share 88% of the time where 80% was promised.
ANSWER_SPREAD = 0.5
# How far a gap between two forecast click rates can be trusted. Fitted on 300 practice headline
# tests. On 300 unseen ones, "94% sure" was right 96% of the time and "86% sure" 84%.
CLICK_TRUST = 3.5
# How feelings add up to buying a thing at a price: where it starts, then a weight for each number in
# felt_view(). Fitted on 40 products by benchmark_feelings.py weights. On products it had never seen it
# was 7.7 points off, against 9.0 for the forecast alone, and no real answers are shown to the AI.
FELT = (0.263, (0.07, -0.115, -0.042, 0.225, 0.233, 0.608, -0.041, -0.333))
DRAWS = 20_000
SURE = 0.95  # real visitors have settled it


def _logit(share):
    share = np.clip(np.asarray(share, float), 0.0005, 0.9995)
    return np.log(share / (1 - share))


def _share(logit):
    return 1 / (1 + np.exp(-np.asarray(logit, float)))


def sharpen(share, stretch=STRETCH):
    """The AI's forecast (0 to 1) without its timidness."""
    return float(_share(stretch * _logit(share)))


def felt_view(said, numbers):
    """What the formula looks at. numbers come from llm.price_feelings, said is the picture forecast (0 to 1).

    Need, price pain and guilt, then three shares, then how far the price is above normal and above fair.
    Want and habit add nothing to these. Doubt is left out on purpose: supermarket brands are all
    trusted, so its fitted weight was noise with the wrong sign and would flatter an unknown product.
    """
    _, need, pain, _, guilt, _, yes, normal, fair, buyers = numbers
    shares = _logit(np.clip([said, yes / 100, buyers / 100], 0.01, 0.99))
    return np.array([need, pain, guilt, *shares, -np.log(normal), -np.log(fair)])


def felt(said, numbers):
    """The share who would buy, from what the crowd feels. Takes the place of sharpen() when there is a price."""
    start, weights = FELT
    return float(_share(start + felt_view(said, numbers) @ np.array(weights)))


def likely(share, inside=0.8, spread=SPREAD):
    """(low, high) around a sharpened forecast. The real share should land inside this often."""
    reach = spread * NormalDist().inv_cdf((1 + inside) / 2)
    return tuple(float(x) for x in _share(_logit(share) + np.array([-reach, reach])))


def launches(shares, count=DRAWS, seed=0, spread=SPREAD):
    """What could really happen: one row for each imagined launch, one real share for each option."""
    return _share(_logit(shares) + spread * np.random.default_rng(seed).standard_normal((count, len(shares))))


def _wins(rows):
    return np.bincount(rows.argmax(axis=1), minlength=rows.shape[1]) / len(rows)


def chances(shares, spread=SPREAD):
    """How often each option comes out best. Options with the same forecast get the same chance."""
    shares = np.asarray(shares, float)
    won = _wins(launches(shares, spread=spread))
    return [float(won[shares == share].mean()) for share in shares]


def with_real_people(shares, counts):
    """The forecast after real visitors: {"chances": [...], "more": people still needed for each version}.

    counts is [(said yes, saw it)]. The forecast only gives a head start on which version is
    better, never on how many really act, because far fewer do in real life than say they would.
    With many visitors the head start fades away. more is 0 when it is settled and None when
    the versions are so close that no sensible number of visitors would settle it.
    """
    yes, saw = np.asarray(counts, float).T
    start = _logit(shares)
    pull = np.linalg.inv((DOUBT * SPREAD) ** 2 * np.eye(len(start)) + 3.0**2)  # the shared 3.0: any real rate is possible
    x = np.where(saw > 0, _logit((yes + 0.5) / (saw + 1)), start)
    for _ in range(50):
        p = _share(x)
        curve = np.diag(saw * p * (1 - p)) + pull
        step = np.linalg.solve(curve, yes - saw * p - pull @ (x - start))
        x += np.clip(step, -1, 1)
        if np.abs(step).max() < 1e-9:
            break
    cov = np.linalg.inv(curve)
    noise = np.random.default_rng(0).standard_normal((DRAWS, len(x)))
    won = _wins(x + noise @ np.linalg.cholesky(cov).T)
    return {"chances": [float(w) for w in won], "more": _more_people(x, cov, won.max())}


def _more_people(x, cov, best):
    if best >= SURE:
        return 0
    first, second = np.argsort(-x)[:2]
    gap = x[first] - x[second]
    now = cov[first, first] + cov[second, second] - 2 * cov[first, second]
    needed = (gap / NormalDist().inv_cdf(SURE)) ** 2
    if needed == 0:
        return None
    p = _share(x[[first, second]])
    more = max(0.0, 1 / needed - 1 / now) * (1 / (p * (1 - p))).sum()
    return None if more > 20_000 else max(10, int(round(float(more), -1 if more < 1000 else -2)))


def click_chances(clicks, count=DRAWS, seed=0):
    """How likely each headline is to get the most clicks, if one of them really is better."""
    logs = np.log(np.asarray(clicks, float) + 0.3)
    noise = np.random.default_rng(seed).standard_normal((count, len(logs))) / (CLICK_TRUST * np.sqrt(2))
    return np.bincount((logs + noise).argmax(axis=1), minlength=len(logs)) / count
