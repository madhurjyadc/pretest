import numpy as np

def cosine_similarity(a, b):
    cs = (np.dot(a,b))/(np.linalg.norm(a) * np.linalg.norm(b))
    return cs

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
