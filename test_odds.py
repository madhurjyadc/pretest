import numpy as np
import pytest

from odds import (
    TAUGHT,
    chances,
    click_chances,
    felt,
    launches,
    likely,
    sharpen,
    with_real_people,
)


def test_sharpening_moves_forecasts_away_from_the_middle_and_keeps_their_order():
    assert sharpen(0.5) == pytest.approx(0.5)
    assert sharpen(0.3) < 0.3 and sharpen(0.7) > 0.7
    steps = [sharpen(share) for share in np.linspace(0.01, 0.99, 50)]
    assert steps == sorted(steps) and 0 < steps[0] and steps[-1] < 1


@pytest.mark.parametrize("share", [0, 0.04, 0.5, 0.97, 1])
def test_the_likely_range_holds_the_forecast_and_stays_a_share(share):
    low, high = likely(share)
    assert 0 <= low < high <= 1
    assert low - 0.01 <= share <= high + 0.01


def test_the_likely_range_holds_as_many_imagined_launches_as_it_says():
    low, high = likely(0.3)
    rows = launches([0.3])
    assert np.mean((rows > low) & (rows < high)) == pytest.approx(0.8, abs=0.01)


def test_a_bigger_lead_wins_more_often():
    assert chances([0.4, 0.4]) == pytest.approx([0.5, 0.5], abs=0.01)
    small, big = chances([0.4, 0.45])[1], chances([0.4, 0.8])[1]
    assert 0.5 < small < 0.7 and 0.9 < big < 1
    assert sum(chances([0.1, 0.3, 0.6])) == pytest.approx(1)


def test_without_visitors_the_forecast_leads_but_counts_for_less():
    assert 0.6 < with_real_people([0.3, 0.6], [(0, 0), (0, 0)])["chances"][1] < chances([0.3, 0.6])[1]


def test_a_handful_of_visitors_never_settles_a_strong_forecast():
    assert with_real_people([0.23, 0.77], [(3, 60), (5, 60)])["more"] > 0


def test_a_few_visitors_nudge_the_forecast_and_many_overrule_it():
    before = chances([0.3, 0.6])[0]
    few = with_real_people([0.3, 0.6], [(4, 40), (2, 40)])["chances"][0]
    many = with_real_people([0.3, 0.6], [(400, 4000), (200, 4000)])
    assert before < few < 0.9
    assert many["chances"][0] > 0.99 and many["more"] == 0


def test_the_forecast_gives_a_head_start_when_it_agrees_with_the_visitors():
    counts = [(5, 100), (9, 100)]
    assert with_real_people([0.3, 0.6], counts)["chances"][1] > with_real_people([0.4, 0.4], counts)["chances"][1]


def test_a_real_rate_far_below_the_forecast_says_nothing_about_who_is_better():
    alike = with_real_people([0.5, 0.5], [(20, 1000), (20, 1000)])
    assert alike["chances"] == pytest.approx([0.5, 0.5], abs=0.02)
    assert alike["more"] is None


def test_more_visitors_are_asked_for_while_it_is_open_and_fewer_when_the_gap_is_wide():
    narrow = with_real_people([0.4, 0.4], [(10, 200), (13, 200)])["more"]
    wide = with_real_people([0.4, 0.4], [(6, 100), (13, 100)])["more"]
    assert 0 < wide < narrow


def test_forecasts_of_rare_things_still_help():
    counts = [(1, 100), (1, 100)]
    assert with_real_people([sharpen(0.02), sharpen(0.01)], counts)["chances"][0] > 0.6


def test_nobody_saying_yes_yet_is_fine():
    result = with_real_people([0.4, 0.5, 0.6], [(0, 30), (0, 30), (3, 30)])
    assert sum(result["chances"]) == pytest.approx(1) and result["chances"][2] > 0.8


def test_a_forecast_that_saw_real_answers_is_sharpened_less():
    assert 0.8 < sharpen(0.8, TAUGHT) < sharpen(0.8)
    assert sharpen(0.5, TAUGHT) == pytest.approx(0.5)


def feelings(need=5, pain=5, guilt=3, yes=40, normal=1.0, fair=1.0, buyers=50, doubt=2):
    return [5, need, pain, doubt, guilt, 5, yes, normal, fair, buyers]


def test_feelings_push_the_share_the_way_they_should():
    usual = felt(0.4, feelings())
    assert 0.2 < usual < 0.7
    assert felt(0.4, feelings(need=9)) > usual > felt(0.4, feelings(pain=9))
    assert usual > felt(0.4, feelings(guilt=9)) and usual > felt(0.4, feelings(normal=0.5, fair=0.5))
    assert felt(0.4, feelings(doubt=10)) == usual  # its fitted weight was noise, so it may not flatter unknown things


@pytest.mark.parametrize("extreme", [0, 100])
def test_feelings_never_give_more_than_everyone(extreme):
    assert 0 < felt(extreme / 100, feelings(yes=extreme, buyers=extreme)) < 1


def test_the_headline_with_more_clicks_is_more_likely_to_win():
    close, far = click_chances([14, 15]), click_chances([10, 20])
    assert close[1] > 0.5 and far[1] > 0.95 and far[1] > close[1]
    assert sum(click_chances([1, 5, 5, 0])) == pytest.approx(1)
