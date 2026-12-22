import warnings

import numpy as np
import pytest

from benchmark_panel import split_answers
from llm import flesh_out_personas, rate_sentences
from ssr import (
    ks_similarity,
    mean_intent,
    opening_sentence,
    score_response,
    similarities_to_pmf,
)

SIMS = [0.71, 0.73, 0.75, 0.79, 0.77]


def test_pmf_matches_hand_computed_example():
    pmf = similarities_to_pmf(SIMS)
    assert pmf == pytest.approx([0.0, 0.1, 0.2, 0.4, 0.3])
    assert mean_intent(pmf) == pytest.approx(3.90)


def test_lower_temperature_sharpens_the_pmf():
    pmf = similarities_to_pmf(SIMS, temperature=0.5)
    assert pmf == pytest.approx(np.array([0, 1, 4, 16, 9]) / 30)
    assert pmf.max() > similarities_to_pmf(SIMS).max()


def test_equal_similarities_give_uniform_pmf():
    assert similarities_to_pmf([0.5] * 5) == pytest.approx([0.2] * 5)


def test_zero_vector_gives_uniform_pmf_without_warnings():
    anchors = np.eye(5)[None, :, :]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        pmf = score_response(np.zeros(5), anchors)
    assert pmf == pytest.approx([0.2] * 5)


def test_score_response_averages_across_anchor_sets():
    forward = np.eye(5)
    backward = forward[::-1]
    pmf = score_response(forward[4], np.stack([forward, backward]))
    assert pmf == pytest.approx([0.5, 0, 0, 0, 0.5])
    assert mean_intent(pmf) == pytest.approx(3.0)


def test_ks_similarity():
    low, high = np.eye(5)[0], np.eye(5)[4]
    assert ks_similarity(low, low) == pytest.approx(1.0)
    assert ks_similarity(low, high) == pytest.approx(0.0)


def test_non_positive_temperature_is_rejected():
    with pytest.raises(ValueError):
        similarities_to_pmf(SIMS, temperature=0)


def test_opening_sentence_keeps_the_decision_and_drops_the_reasons():
    assert opening_sentence("  I'd pass. It looks great, though.") == "I'd pass."
    assert opening_sentence("No way! At $3.50 it's too much.") == "No way!"
    assert opening_sentence("At $3.50 I'd buy it") == "At $3.50 I'd buy it"
    assert opening_sentence("") == ""


def test_personas_are_written_without_seeing_the_product():
    seen = []

    def ask(system, prompt, **_):
        seen.append(system + prompt)
        return '[{"name": "Asha"}]'

    brief = {"name": "Zorblat", "description": "Doorstep repairs", "audience": "Commuters"}
    people = flesh_out_personas(ask, brief, [{"id": "p1", "age": 30}])
    assert people == [{"name": "Asha", "id": "p1", "age": 30}]
    assert "Commuters" in seen[0]
    assert "Zorblat" not in seen[0]
    assert "Doorstep" not in seen[0]


def test_split_answers_needs_exactly_the_asked_number():
    text = "1. I'd pass. It costs $3.50.\n\n2. **I'd buy it.** Good price."
    assert split_answers(text, 2) == ["I'd pass. It costs $3.50.", "I'd buy it. Good price."]
    assert split_answers(text, 3) is None


def test_rate_sentences_rejects_a_reply_with_a_missing_rating():
    assert rate_sentences(lambda *_: "1: 1.2\n2: 4", ["No.", "Sure."]) == [1.2, 4.0]
    with pytest.raises(ValueError, match="expected 2 ratings"):
        rate_sentences(lambda *_: "1: 1.2", ["No.", "Sure."])
