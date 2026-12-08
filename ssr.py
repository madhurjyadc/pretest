import numpy as np

def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float: ...

def similarities_to_pmf(
    sims: np.ndarray,
    temperature: float = 1.0,
    epsilon: float = 0.0,
) -> np.ndarray: ...

def score_response(
    response_vec: np.ndarray,
    anchor_set_vecs: np.ndarray, #shape: (num_sets, 5, embed_dim)
    temperature: float = 1.0,
    epsilon: float = 0.0,
) -> np.ndarray: ...

def mean_intent(pmf: np.ndarray) -> float: ...
