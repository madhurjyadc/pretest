import warnings

import numpy as np
import pytest

from benchmark_panel import split_answers
from llm import (
    flesh_out_personas,
    forecast_crowd,
    forecast_share,
    price_feelings,
    rate_sentences,
)
from report import verdict
from ssr import (
    ks_similarity,
    learn_from_surprises,
    mean_intent,
    minds_to_change,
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


def forecast(reply):
    return forecast_share(lambda *_: reply, b"", "image/png", "US adults", "buy")


def test_forecast_reads_the_percent_on_the_last_line():
    assert forecast("35") == 0.35
    assert forecast("1. Usually $5, so 40% above.\n2. About 60%.\n\n22%") == 0.22
    assert forecast("**7.5%**") == 0.075


@pytest.mark.parametrize("reply", ["", "between 20 and 30", "140", "I can't say", "35%\nHope that helps"])
def test_forecast_rejects_anything_that_is_not_one_percent(reply):
    with pytest.raises(ValueError, match="expected a percent"):
        forecast(reply)


def test_verdict_names_a_winner_only_when_the_lead_is_clear():
    def kind(*shares):
        return verdict([{"in_100": share} for share in shares])

    clear, close = kind(15, 45), kind(30, 31)
    assert (clear["kind"], clear["lead"]) == ("clear", 30) and clear["chance"] > 80
    assert (close["kind"], close["lead"]) == ("close", 1) and 50 <= close["chance"] < 60
    assert kind(0, 2)["kind"] == "close"
    assert kind(1, 99)["chance"] == 99  # never certain
    assert kind(30, None) == {"kind": "one", "lead": None, "chance": None}
    assert kind(None) is None


def test_surprises_move_a_person_the_way_they_surprised_us():
    past, same = [0.4] * 10, [0.0] * 10
    eager = learn_from_surprises(past, same, [1] * 10, [0.4], [0.0])[0]
    unknown = learn_from_surprises([], [], [], [0.4], [0.0])[0]
    never = learn_from_surprises(past, same, [0] * 10, [0.4], [0.0])[0]
    assert never < unknown < eager


def test_surprises_learn_how_a_condition_moves_someone():
    prices = [-0.8, -0.6, -0.4, 0.4, 0.6, 0.8]
    careful = learn_from_surprises([0.5] * 6, prices, [1, 1, 1, 0, 0, 0], [0.5, 0.5], [-0.7, 0.7])
    assert careful[0] > 0.7 and careful[1] < 0.5


def test_more_history_moves_the_forecast_further():
    def after(n):
        return learn_from_surprises([0.3] * n, [0.0] * n, [1] * n, [0.3], [0.0])[0]

    assert after(1) < after(5) < after(20) < 1


def test_crowd_forecast_reads_one_share_per_condition():
    options = [("Milk", [("at $2", None), ("at $4", None)]), ("Candy", [("at $3", None)])]
    assert forecast_crowd(lambda *_: "1: 80\n2: 45.5\n3: 20", "adults", "Buy?", options) == [0.8, 0.455, 0.2]
    with pytest.raises(ValueError):
        forecast_crowd(lambda *_: "1: 80\n2: 45", "adults", "Buy?", options)


def test_crowd_forecast_shows_past_results_only_when_given():
    seen = []

    def ask(_, prompt):
        seen.append(prompt)
        return "1: 50"

    options = [("Milk", [("at $2", None)])]
    forecast_crowd(ask, "adults", "Buy?", options)
    forecast_crowd(ask, "adults", "Buy?", options, [("Eggs", [("at $3", 0.89)])])
    assert "real people said" not in seen[0]
    assert "- Eggs: at $3 -> 89%" in seen[1]


@pytest.mark.parametrize(("share", "ratings", "changes"), [
    (0.62, [4, 4, 4, 4, 2, 2, 1.5, 1.5, 1, 1], {4: True, 5: True}),  # too few said yes: the nearest two do
    (0.20, [5, 4, 4, 2, 2, 2, 2, 2, 2, 2], {2: False}),  # too many: the least sure one doesn't
    (0.40, [4, 4, 4, 3, 2, 2, 2, 2, 2, 2], {}),  # the torn one could be the fourth
    (0.60, [4, 4, 4, 3, 2, 1, 1, 1, 1, 1], {4: True, 5: True}),
    (0.00, [1] * 10, {}),
    (1.00, [1] * 10, dict.fromkeys(range(10), True)),
])
def test_a_panel_is_moved_as_little_as_possible_to_match_the_crowd(share, ratings, changes):
    assert minds_to_change(share, [(i, rating, i) for i, rating in enumerate(ratings)]) == changes


def feel(reply):
    return price_feelings(lambda *_: reply, b"", "image/png", "US adults", ["Milk: $3"])


def test_feelings_are_read_from_the_first_line_and_prices_become_ratios():
    found = feel("1: 6, 4, 8, 2, 5, 3, 35, 1,200, 600, 900, 55\n2: 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1")
    assert found == [6, 4, 8, 2, 5, 3, 35, 0.5, 0.75, 55]


def test_no_price_is_an_answer_and_a_garbled_one_is_not():
    assert feel("No price.") is None
    for bad in ("", "1: 6, 4", "1: 60, 4, 8, 2, 5, 3, 35, 6, 4, 5, 55", "1: 6, 4, 8, 2, 5, 3, 35, 0, 4, 5, 55"):
        with pytest.raises(ValueError):
            feel(bad)
