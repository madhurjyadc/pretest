"""Links for people without an account, real answers, comments, and working together."""

import re

import pytest

import accounts
import app as web
import limits
import links
import project as proj
from test_accounts import (  # noqa: F401 - provider is a fixture
    ADA,
    BOB,
    browser,
    provider,
)
from test_app import new_project, new_test, post, state, wait


@pytest.fixture(autouse=True)
def nobody_has_tried_yet():
    limits._seen.clear()


@pytest.fixture
def ada(provider):  # noqa: F811
    return browser(provider, ADA)


def a_test(ada):
    project, audience = new_project(ada)
    url = new_test(ada, "Tea", "Chai", project=project)
    wait()
    return project, audience, url


def path_of(reply):
    assert reply.status_code == 200, reply.json
    return re.sub(r"^https?://[^/]+", "", reply.json["url"])


def someone():
    return web.app.test_client()


def test_real_people_answer_without_an_account_and_are_counted_once(ada):
    _, _, url = a_test(ada)
    link = path_of(post(ada, f"{url}/links", kind="vote"))
    seen = set()
    for i in range(4):
        person = someone()
        page = person.get(link)
        assert page.status_code == 200 and "Would you buy this product?" in page.text
        seen.add("Tea" if "<blockquote>Tea" in page.text else "Chai")
        assert person.get(link).text.count("<blockquote>") == 1
        person.post(link, data={"choice": "0" if i < 3 else "1"})
        assert "Thank you" in person.get(link).text
        person.post(link, data={"choice": "0"})  # a second try changes nothing
    counts = [o["counts"] for o in state(ada, url)["options"]]
    assert seen == {"Tea", "Chai"} and [c[1] for c in counts] == [2, 2] and sum(c[0] for c in counts) == 3


def test_nobody_can_answer_something_that_was_never_shown(ada):
    _, _, url = a_test(ada)
    link = path_of(post(ada, f"{url}/links", kind="vote"))
    someone().post(link, data={"choice": "0"})
    person = someone()
    person.get(link)
    person.post(link, data={"choice": "7"})
    person.post(link, data={"choice": "yes"})
    assert all(o["counts"] is None for o in state(ada, url)["options"])


def test_one_address_cannot_flood_a_vote(ada):
    _, _, url = a_test(ada)
    link = path_of(post(ada, f"{url}/links", kind="vote"))
    for _ in range(45):
        person = someone()
        person.get(link)
        person.post(link, data={"choice": "0"})
    assert sum(o["counts"][1] for o in state(ada, url)["options"]) == 40


def test_a_question_and_a_price_collect_real_answers(ada):
    project, audience = new_project(ada)
    question = post(ada, f"/project/{project}/studies", kind="question", text="Tea or coffee?", choices="Tea\nCoffee").json["url"]
    price = post(ada, f"/project/{project}/studies", kind="price", what="A tea box", low="10", high="40").json["url"]
    wait()
    for url in (question, price):
        link = path_of(post(ada, f"{url}/links", kind="vote", audience=audience))
        person = someone()
        assert ("Tea or coffee?" if url == question else "A tea box") in person.get(link).text
        person.post(link, data={"choice": "0"})
    assert ada.get(f"{question}/state").json["crowds"][0]["real"] == [1, 0]
    real = ada.get(f"{price}/state").json["crowds"][0]["real"]
    assert sum(saw for _, saw in real) == 1 and sum(yes for yes, _ in real) == 1
    post(ada, question, kind="question", text="And now?", choices="Yes\nNo")
    assert ada.get(f"{question}/state").json["crowds"][0]["real"] is None


def test_a_shared_result_shows_one_result_and_takes_comments_as_plain_text(ada):
    _, _, url = a_test(ada)
    link = path_of(post(ada, f"{url}/links", kind="result"))
    page = someone().get(link)
    assert page.status_code == 200 and "Tea" in page.text and "noindex" in page.text and "ada@example.com" not in page.text.lower()
    someone().post(link, data={"name": "Zed", "words": "<script>alert(1)</script>"})
    assert "&lt;script&gt;alert(1)" in someone().get(link).text
    kept = state(ada, url)["links"][0]
    assert kept["comments"][0]["name"] == "Zed"
    after = post(ada, f"/links/{kept['id']}/comments/{kept['comments'][0]['id']}/delete").json
    assert after["comments"] == []


def test_comments_can_be_switched_off(ada):
    _, _, url = a_test(ada)
    made = post(ada, f"{url}/links", kind="result")
    post(ada, f"/links/{made.json['id']}", quiet="1")
    assert someone().post(path_of(made), data={"name": "Zed", "words": "Hi"}).status_code == 404
    assert "<form" not in someone().get(path_of(made)).text


def test_a_link_that_is_off_wrong_or_about_something_deleted_opens_nothing(ada):
    _, _, url = a_test(ada)
    vote, result = (post(ada, f"{url}/links", kind=kind) for kind in ("vote", "result"))
    assert someone().get(path_of(vote).replace("/v/", "/r/")).status_code == 404
    assert someone().get("/r/" + "0" * 24).status_code == 404 and someone().get("/r/..%2f..%2fsecret").status_code in (401, 404)
    post(ada, f"/links/{vote.json['id']}", on="0")
    assert someone().get(path_of(vote)).status_code == 404
    post(ada, f"{url}/delete")
    assert someone().get(path_of(result)).status_code == 404


def test_only_the_pictures_of_that_test_can_be_fetched(ada):
    _, _, url = a_test(ada)
    link = path_of(post(ada, f"{url}/links", kind="result"))
    name = state(ada, url)["options"][0]["name"]
    assert someone().get(f"{link}/img/{name}").status_code == 200
    assert someone().get(f"{link}/img/..%2fbrief.json").status_code in (401, 404)


def test_people_join_a_project_with_a_link_and_can_be_removed(provider, ada):  # noqa: F811
    project, _, url = a_test(ada)
    invite = path_of(post(ada, f"/project/{project}/invite"))
    assert someone().get(invite, headers={"Accept": "text/html"}).status_code == 303  # sign in first
    bob = browser(provider, BOB)
    assert bob.get(url).status_code == 404
    assert "Ada invites you" in bob.get(invite).text
    assert bob.post(invite).status_code == 303
    assert bob.get(url).status_code == 200 and "Bob" in ada.get(f"/project/{project}").text
    assert post(bob, f"/project/{project}/delete").status_code == 400 and post(bob, f"/project/{project}/invite").status_code == 400
    bobs = accounts.welcome(BOB)["id"]
    ada.post(f"/project/{project}/members/{bobs}/remove")
    assert bob.get(url).status_code == 404 and ada.get(url).status_code == 200


def test_a_member_can_leave_but_not_remove_others(provider, ada):  # noqa: F811
    project, _, _ = a_test(ada)
    invite = path_of(post(ada, f"/project/{project}/invite"))
    bob = browser(provider, BOB)
    bob.post(invite)
    owner, bobs = accounts.welcome(ADA)["id"], accounts.welcome(BOB)["id"]
    assert post(bob, f"/project/{project}/members/{owner}/remove").status_code == 400
    assert post(bob, f"/project/{project}/members/{bobs}/remove").json["url"] == "/"
    assert bob.get(f"/project/{project}").status_code == 404


def test_versions_are_shown_equally_often(ada):
    _, audience, url = a_test(ada)
    link = links.find(post(ada, f"{url}/links", kind="vote").json["id"])
    shown = [links.hand_out(link)["show"] for _ in range(10)]
    assert sorted(shown.count(name) for name in set(shown)) == [5, 5]
    assert proj.read_json(links._folder() / f"{link['id']}.json", {})["audience"] == audience
