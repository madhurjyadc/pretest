"""Questions with several answers, and looking for a price."""

import library
import studies
from test_app import WHO, client, new_project, post, wait  # noqa: F401 - client is a fixture

ASK = {"kind": "question", "text": "Where would you look first?", "choices": "Search\nA friend\nSocial media"}
SELL = {"kind": "price", "what": "A weekly fruit box", "low": "$10", "high": "40"}


def ask(client, project=None, **fields):  # noqa: F811
    project = project or new_project(client)[0]
    made = post(client, f"/project/{project}/studies", **fields)
    assert made.status_code == 200, made.json
    return client.get(f"{made.json['url']}/state").json


def test_a_question_goes_all_the_way_to_a_result(client):  # noqa: F811
    now = ask(client, **ASK)
    crowd = now["crowds"][0]
    assert now["run"]["state"] == "done" and crowd["in_100"] == [50, 25, 25] and crowd["top"] == 0
    assert [sum(p["answer"] == i for p in crowd["people"].values()) for i in range(3)] == [5, 3, 2]
    assert all(low <= n <= high for n, (low, high) in zip(crowd["in_100"], crowd["likely"], strict=True))
    page = client.get(f"/s/{now['id']}")
    assert page.status_code == 200 and "Where would you look first?" in page.text


def test_a_rating_has_an_average(client):  # noqa: F811
    now = ask(client, kind="question", text="How easy is it to cancel?", scale="easy")
    assert now["choices"] == studies.SCALES["easy"] and 1 <= now["crowds"][0]["mean"] <= 5
    assert now["headline"].endswith("out of 5 on average")


def test_a_price_search_names_a_price_and_a_cost_changes_it_without_asking_again(client):  # noqa: F811
    now = ask(client, **SELL)
    assert now["prices"][0] == 10 and now["prices"][-1] == 40 and now["headline"].startswith("Charge about $")
    assert len(client.crowd.forecasts) == 1
    dearer = post(client, f"/s/{now['id']}", cost="9").json
    assert dearer["crowds"][0]["price"] > now["crowds"][0]["price"] and len(client.crowd.forecasts) == 1


def test_a_second_audience_is_asked_without_asking_the_first_again(client):  # noqa: F811
    project, first = new_project(client)
    now = ask(client, project, **ASK)
    other = post(client, f"/project/{project}/audiences", **(WHO | {"name": "Others"})).json["id"]
    post(client, f"/s/{now['id']}/run", audience=other)
    after = client.get(f"/s/{now['id']}/state").json
    assert [c["id"] for c in after["crowds"]] == [first, other] and len(client.crowd.forecasts) == 2


def test_new_words_ask_everyone_again(client):  # noqa: F811
    now = ask(client, **ASK)
    post(client, f"/s/{now['id']}", kind="question", text="And now?", choices="Yes\nNo")
    after = client.get(f"/s/{now['id']}/state").json
    assert after["crowds"][0]["in_100"] == [50, 50] and after["text"] == "And now?"


def test_a_finished_result_keeps_the_audience_it_asked(client):  # noqa: F811
    project, audience = new_project(client)
    now = ask(client, project, **ASK)
    library.save_audience(audience, audience="Someone else entirely", people=[])
    assert client.get(f"/s/{now['id']}/state").json["crowds"][0]["crowd"]["audience"] == now["crowds"][0]["crowd"]["audience"]
    assert client.get(f"/s/{now['id']}").status_code == 200


def test_what_is_missing_is_said_in_words(client):  # noqa: F811
    project, _ = new_project(client)
    for fields, words in (
        (ASK | {"text": ""}, "question"), (ASK | {"choices": "Only one"}, "answers"), (SELL | {"low": "50"}, "highest"),
        (SELL | {"high": "lots"}, "numbers"), (SELL | {"what": ""}, "selling"),
    ):
        reply = post(client, f"/project/{project}/studies", **fields)
        assert reply.status_code == 400 and words in reply.json["error"]
    assert not library.studies(project)


def test_a_garbled_answer_can_be_tried_again(client, monkeypatch):  # noqa: F811
    good = client.crowd.forecast
    monkeypatch.setattr(studies.exp, "make_forecaster", lambda *_: lambda *_: "no idea")
    now = ask(client, **ASK)
    assert now["run"]["state"] == "error" and now["crowds"] == []
    monkeypatch.setattr(studies.exp, "make_forecaster", lambda *_: good)
    post(client, f"/s/{now['id']}/run")
    assert client.get(f"/s/{now['id']}/state").json["crowds"][0]["in_100"] == [50, 25, 25]


def test_studies_stand_in_the_lists_and_can_be_deleted(client):  # noqa: F811
    project, _ = new_project(client)
    now = ask(client, project, **SELL)
    assert all(f"/s/{now['id']}" in client.get(page).text for page in ("/", f"/project/{project}"))
    post(client, f"/s/{now['id']}/delete")
    wait()
    assert client.get(f"/s/{now['id']}").status_code == 404


def test_ten_seats_always_add_up():
    for shares in ([1], [0.33, 0.33, 0.34], [0.05] * 20, [0.96, 0.02, 0.02]):
        assert sum(studies.seats(shares)) == 10


def test_several_audiences_can_be_asked_at_once(client):  # noqa: F811
    project, first = new_project(client)
    other = post(client, f"/project/{project}/audiences", **(WHO | {"name": "Others"})).json["id"]
    now = ask(client, project, **ASK, audience=[first, other, "someone-elses"])
    assert [c["id"] for c in now["crowds"]] == [first, other] and now["headline"]
    page = client.get(f"/project/{project}").text
    assert page.count('type="checkbox" name="audience"') == 2


HEADS = {"kind": "headline", "choices": "Cook more at home\n5 dinners from what is in your fridge\nWhy we stopped ordering in"}


def test_headlines_are_each_judged_alone_after_real_past_tests(client):  # noqa: F811
    now = ask(client, **HEADS)
    crowd = now["crowds"][0]
    assert crowd["clicks"] == [10, 15, 20] and crowd["top"] == 2 and sum(crowd["in_100"]) == 100
    assert now["headline"].startswith("Go with “Why we stopped") and crowd["chance"] >= 80
    mine = HEADS["choices"].splitlines()
    assert len(client.crowd.forecasts) == 3
    for prompt in client.crowd.forecasts:
        assert sum(h in prompt for h in mine) == 1 and prompt.count(" of 1,000 clicked:") == 200


def test_better_headlines_are_tested_against_the_best_one(client):  # noqa: F811
    now = ask(client, **HEADS)
    made = post(client, f"/s/{now['id']}/better").json["url"]
    wait()
    after = client.get(f"{made}/state").json
    assert after["choices"] == ["Why we stopped ordering in", "A new idea", "Another idea"] and after["crowds"]


def test_a_copy_can_be_changed_without_touching_the_first(client):  # noqa: F811
    now = ask(client, **ASK)
    copy = post(client, f"/s/{now['id']}/copy").json["url"]
    assert client.get(f"{copy}/state").json["crowds"] == []
    post(client, copy, kind="question", text="Changed?", choices="Yes\nNo")
    assert client.get(f"/s/{now['id']}/state").json["text"] == ASK["text"]
