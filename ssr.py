"""Semantic Similarity Rating math. Pure numpy, no API calls."""

import re

import numpy as np


def opening_sentence(text):
    """The sentence that states the decision. Reasons after it mix pros and cons,
    which pulls a clear "no" towards the middle of the scale."""
    return re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)[0]


def cosine_similarity(a, b):
    norm = np.linalg.norm(a) * np.linalg.norm(b)
    if norm == 0:
        return 0.0
    return float(np.dot(a, b) / norm)


def similarities_to_pmf(sims, temperature=1.0, epsilon=0.0):
    if temperature <= 0:
        raise ValueError("temperature must be greater than 0")
    sims = np.asarray(sims, dtype=float)
    shifted = sims - sims.min()
    shifted[np.argmin(sims)] += epsilon
    if np.all(shifted == 0):
        return np.full(len(sims), 1 / len(sims))
    pmf = shifted / shifted.sum()
    pmf = pmf ** (1 / temperature)
    return pmf / pmf.sum()


def score_response(response_vec, anchor_set_vecs, temperature=1.0, epsilon=0.0):
    """Average the PMFs from every anchor set. anchor_set_vecs is (sets, 5, dims)."""
    pmfs = [
        similarities_to_pmf(
            [cosine_similarity(response_vec, anchor) for anchor in anchor_set],
            temperature,
            epsilon,
        )
        for anchor_set in anchor_set_vecs
    ]
    return np.mean(pmfs, axis=0)


def mean_intent(pmf):
    return float(np.dot(np.arange(1, len(pmf) + 1), pmf))


def ks_similarity(pmf_a, pmf_b):
    """1 minus the largest gap between the two CDFs; 1.0 means identical."""
    return float(1 - np.max(np.abs(np.cumsum(pmf_a) - np.cumsum(pmf_b))))


# Fitted once on 126 practice shoppers (benchmark_history.py). Do not retune on the check group.
LEAN_SHIFT, LEAN_SCALE, LEAN_SPREAD, CONDITION_SPREAD = 0.53, 1.09, 0.88, 1.32


def _logit(chance):
    chance = np.clip(chance, 0.02, 0.98)
    return LEAN_SHIFT + LEAN_SCALE * np.log(chance / (1 - chance))


def learn_from_surprises(past_chance, past_condition, past_yes, chance, condition):
    """One person's chances of saying yes, corrected by how their past choices surprised the AI.

    past_chance: what the AI forecast for past choices without seeing them. past_yes: what the
    person did (0 or 1). condition: what changed between choices, centred on 0, such as price
    against the usual price. Learns how easily the person says yes and how strongly the
    condition moves them, and stays near the AI's own forecast when there is little history.
    """
    base = _logit(np.asarray(past_chance, float))
    features = np.column_stack([np.ones(len(base)), np.asarray(past_condition, float)])
    pull = np.diag([LEAN_SPREAD**-2, CONDITION_SPREAD**-2])
    person = np.zeros(2)
    for _ in range(25):
        p = 1 / (1 + np.exp(-(base + features @ person)))
        slope = features.T @ (np.asarray(past_yes) - p) - pull @ person
        person += np.linalg.solve((features * (p * (1 - p))[:, None]).T @ features + pull, slope)
    return 1 / (1 + np.exp(-(_logit(np.asarray(chance, float)) + person[0] + person[1] * np.asarray(condition, float))))


def stance(rating):
    if rating is None:
        return None
    return "yes" if rating >= 3.5 else "no" if rating <= 2.5 else "torn"


def minds_to_change(share, people):
    """Who has to answer the other way for a small panel to split like the whole crowd: {id: would they}.

    people is [(id, rating, doubt)]. Simulated people say no far more often than real ones, while
    the forecast of the crowd's share is checked against real shoppers, so the panel follows it.
    As few as possible change, starting with those nearest to the other side; the torn stay torn.
    """
    sides = {id_: stance(rating) for id_, rating, _ in people}
    target = round(share * len(people))
    yes, torn = (list(sides.values()).count(side) for side in ("yes", "torn"))
    nearest = [id_ for id_, *_ in sorted(people, key=lambda p: (-p[1], p[2]))]
    if target > yes + torn:
        return dict.fromkeys([id_ for id_ in nearest if sides[id_] == "no"][: target - yes - torn], True)
    return dict.fromkeys([id_ for id_ in reversed(nearest) if sides[id_] == "yes"][: max(0, yes - target)], False)
