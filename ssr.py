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
