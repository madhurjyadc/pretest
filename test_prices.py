import numpy as np
import pytest

from prices import best, fit, ladder, limits, line


def test_the_ladder_keeps_your_ends_and_rounds_the_rest():
    assert ladder(9, 49) == [9, 16, 22, 28, 36, 42, 49]
    assert ladder(29, 99) == [29, 40, 50, 65, 75, 85, 99]
    for low, high in ((3.49, 6.99), (1, 1.05), (0.5, 20), (10, 11)):
        steps = ladder(low, high)
        assert steps[0] == low and steps[-1] == high and steps == sorted(set(steps))


def test_fewer_people_buy_when_the_price_goes_up_whatever_the_answers_say():
    assert fit([1, 2, 3], [0.6, 0.4, 0.3])(1) > fit([1, 2, 3], [0.6, 0.4, 0.3])(3)
    flat = fit([1, 2, 3], [0.3, 0.4, 0.6])
    assert flat(1) == pytest.approx(flat(3))


def test_the_best_price_earns_the_most_and_a_cost_pushes_it_up():
    asked, shares = [5, 10, 15, 20, 25], [0.9, 0.7, 0.4, 0.15, 0.05]
    found = best(asked, shares)
    earned = {p: e for p, _, e in line(asked, shares, count=200)}
    assert found["earns"] == pytest.approx(max(earned.values()), rel=0.01)
    assert found["low"] <= found["price"] <= found["high"] and found["edge"] is None
    assert best(asked, shares, cost=6)["price"] > found["price"]


def test_it_says_when_the_best_price_may_lie_outside_what_was_asked():
    assert best([1, 2, 3], [0.5, 0.5, 0.5])["edge"] == "high"
    assert best([10, 20, 30], [0.5, 0.1, 0.02])["edge"] == "low"


def test_a_cost_above_every_price_earns_nothing():
    assert best([1, 2, 3], [0.5, 0.4, 0.3], cost=10)["earns"] < 0


def test_limits_cover_the_whole_crowd_once():
    split = limits([0.6, 0.4, 0.45, 0.1])
    assert sum(split) == pytest.approx(1) and min(split) >= 0 and len(split) == 5
    assert np.isclose(split[0], 0.4) and np.isclose(split[-1], 0.1)
