import io
import json
import re
import threading
from pathlib import Path

import pytest
from PIL import Image

import accounts
import app as web
import library
import llm
import project as proj
import report
import run_experiment as exp

WHO = {"audience": "Commuters", "age_min": "20", "age_max": "60"}


class FakeCrowd:
    """Answers every kind of question the app asks, and remembers the prompts."""

    def __init__(self):
        self.prompts = []
        self.forecasts = []
        self.kind = "none"
        self.felt = "no price."

    def __call__(self, system, prompt, image=None, mime=None, temperature=0.5):
        self.prompts.append(system + prompt)
        if "Decide who gave which answer" in prompt:
            seats = [int(n) for n in re.findall(r": (\d+) of them", prompt)]
            given = [a for a, n in enumerate(seats, 1) for _ in range(n)]
            return json.dumps({"people": [{"person": i, "answer": a, "said": f"I'd go with {a}."} for i, a in enumerate(given, 1)], "why": ["It fits."] * len(seats)})
        if "excellent copywriter" in system:
            return '["A new idea", "Another idea"]'
        if "You sort survey questions" in system:
            return self.kind
        if "What do they teach" in prompt:
            return '[{"point": "Low prices win.", "tests": [1, 2]}, {"point": "Seen once.", "tests": [1]}]'
        if "realistic, distinct person" in prompt:
            new = "someone different" in prompt
            return json.dumps([{"name": "Newcomer", "occupation": "baker", "budget_note": "Careful.", "traits": "Calm."}] if new else [
                {"name": f"Person {i}", "occupation": "driver", "budget_note": "Careful.", "traits": "Busy."} for i in range(10)
            ])
        if "Return only JSON with three keys" in prompt:
            return '{"pull": ["fair price"], "push": [], "next": "Say what is included."}'
        if "careful survey coder" in system:
            return "\n".join(f"{line.split('.')[0]}: 4" for line in prompt.splitlines() if line[:1].isdigit())
        if "decided you would not" in prompt:
            return "I'd pass. It costs too much."
        return "I'd probably buy it. The price is fair."

    def forecast(self, *asked):
        prompt = " ".join(str(part) for part in asked)
        self.forecasts.append(prompt)
        if "NEW QUESTIONS" in prompt:  # half pick the first answer, the rest are spread evenly
            others = prompt.rsplit("Answers: ", 1)[1].split("\n")[0].count("|")
            return "1: " + ", ".join(["50", *[str(50 / others)] * others])
        if "NEW HEADLINES" in prompt:  # longer ones get more clicks, among ours
            lines = re.findall(r"^\d+\. (.+)$", prompt.split("NEW HEADLINES")[1], re.MULTILINE)
            ours = {"Cook more at home": 10, "5 dinners from what is in your fridge": 15, "Why we stopped ordering in": 20}
            return "\n".join(f"{i}: {ours.get(line, 12)}" for i, line in enumerate(lines, 1))
        if "For every numbered line" in prompt:  # each price loses ten in a hundred
            count = int(re.search(r"with only (\d+)", prompt)[1])
            return "\n".join(f"{i}: {80 - 10 * i}" for i in range(1, count + 1))
        if "how strongly the crowd as a whole feels" in prompt:
            return self.felt
        return "50%"


@pytest.fixture
def client(tmp_path, monkeypatch):
    crowd = FakeCrowd()
    monkeypatch.setattr(proj, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(web, "runs", {})
    monkeypatch.setattr(accounts, "ready", [])  # whatever .env says
    monkeypatch.setattr(exp, "make_asker", lambda *_: crowd)
    monkeypatch.setattr(exp, "make_writer", lambda *_: crowd)
    monkeypatch.setattr(exp, "make_forecaster", lambda *_: crowd.forecast)
    client = web.app.test_client()
    client.crowd = crowd
    return client


def wait():
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and thread.daemon:
            thread.join(10)


def post(client, url, **data):
    reply = client.post(url, data=data)
    wait()
    return reply


def new_project(client, name="Bikes", **who):
    """A project with one audience. Returns both ids."""
    project = client.post("/projects", data={"name": name}).headers["Location"].split("/")[-1]
    return project, post(client, f"/project/{project}/audiences", **(WHO | who)).json["id"]


def blank(client, project=None):
    return client.post("/new", data={"project": project or new_project(client)[0]}).headers["Location"]


def new_test(client, *words, project=None, **brief):
    """A test with these options, already asked. Returns its address."""
    url = blank(client, project)
    assert post(client, f"{url}/brief", name=words[0], **brief).status_code == 200
    for text in words:
        assert post(client, f"{url}/options", words=text).status_code == 200
    assert post(client, f"{url}/run").status_code == 200
    return url


def state(client, url, crowd=0):
    """The test as one of its audiences sees it."""
    return seen(client.get(f"{url}/state").json, crowd)


def seen(reply, crowd=0):
    return reply | reply["crowds"][crowd]


def png(color="white"):
    out = io.BytesIO()
    Image.new("RGB", (20, 40), color).save(out, "PNG")
    return io.BytesIO(out.getvalue())


def test_typed_options_go_all_the_way_to_a_result(client):
    url = new_test(client, "₹349 bike service", "₹499 bike service")
    now = state(client, url)
    assert [o["words"] for o in now["options"]] == ["₹349 bike service", "₹499 bike service"]
    assert all(o["done"] and o["in_100"] == 50 and len(o["voices"]) == 10 for o in now["options"])
    assert now["verdict"] == {"kind": "close", "lead": 0, "chance": 50}
    assert len(now["people"]) == 10
    for page in (url, f"{url}/report", "/"):
        assert client.get(page).status_code == 200


def test_the_ten_people_split_the_way_the_forecast_does(client):
    voices = state(client, new_test(client, "Tea"))["options"][0]["voices"]
    assert [v["stance"] for v in voices].count("yes") == 5  # the forecast is 50 and all ten first said yes
    assert all(("pass" in v["text"]) == (v["stance"] == "no") for v in voices)


def test_nothing_is_asked_until_run(client):
    url = blank(client)
    post(client, f"{url}/options", words="Tea")
    assert client.crowd.prompts == []


def test_a_run_needs_an_option_and_an_audience(client):
    url = client.post("/new").headers["Location"]
    assert "option" in post(client, f"{url}/run").json["error"]
    post(client, f"{url}/options", words="Tea")
    assert "audience" in post(client, f"{url}/run").json["error"]


def test_an_empty_test_is_reused_and_not_listed(client):
    first, second = (client.post("/new").headers["Location"] for _ in range(2))
    assert first == second
    assert first not in client.get("/").get_data(as_text=True)


def test_an_unnamed_test_takes_the_name_of_its_first_option(client):
    url = client.post("/new").headers["Location"]
    assert post(client, f"{url}/options", words="Tea").json["brief"]["name"] == "Tea"
    assert post(client, f"{url}/options", words="Chai").json["brief"]["name"] == "Tea"


def test_an_example_opens_filled_in(client):
    now = state(client, client.post("/examples/prices").headers["Location"])
    assert len(now["options"]) == 2
    assert now["audience"]


def test_a_picture_works_and_a_fake_one_is_refused(client):
    url = client.post("/new").headers["Location"]
    now = post(client, f"{url}/options", file=(png(), "page.png")).json
    now = seen(now) | {"added": now["added"]}
    assert (now["options"][0]["width"], now["options"][0]["height"]) == (20, 40)
    reply = post(client, f"{url}/options", file=(io.BytesIO(b"not a picture"), "page.png"))
    assert reply.status_code == 400
    assert "picture" in reply.json["error"]
    name = now["added"]
    assert post(client, f"{url}/options/{name}", text="Old page").json["crowds"][0]["options"][0]["label"] == "Old page"


def test_the_seventh_option_is_refused(client):
    url = client.post("/new").headers["Location"]
    codes = [post(client, f"{url}/options", words=f"Tea {i}").status_code for i in range(7)]
    assert codes == [200] * 6 + [400]


def test_a_removed_option_can_be_brought_back_with_its_answers(client):
    url = new_test(client, "Tea", "Chai")
    name = state(client, url)["options"][0]["name"]
    left = post(client, f"{url}/options/{name}/remove").json["crowds"][0]["options"]
    assert [o["words"] for o in left] == ["Chai"]
    back = post(client, f"{url}/options/{name}/restore").json["crowds"][0]["options"]
    assert [o["words"] for o in back] == ["Tea", "Chai"]
    assert back[0]["done"]


def test_new_words_drop_the_old_answers_and_the_old_real_result(client):
    url = new_test(client, "Tea")
    name = state(client, url)["options"][0]["name"]
    post(client, f"{url}/options/{name}/real", yes="50", saw="100")
    changed = post(client, f"{url}/options/{name}", text="Green tea").json["crowds"][0]["options"][0]
    assert (changed["in_100"], changed["voices"], changed["real"]) == (None, [], None)


def test_the_situation_reaches_the_crowd_only_when_given(client):
    new_test(client, "Tea")
    assert not any("The situation" in p for p in client.crowd.forecasts)
    new_test(client, "Tea", situation="At an airport")
    assert any("The situation: At an airport" in p for p in client.crowd.forecasts)


def test_a_new_version_only_asks_about_the_new_version(client):
    url = new_test(client, "Tea for $2")
    before = len(client.crowd.prompts)
    post(client, f"{url}/options", words="Tea for $3")
    post(client, f"{url}/run")
    assert len(client.crowd.prompts) - before == 17  # ten people, one rating call, five asked again, one summary


def test_changing_an_audience_leaves_finished_results_alone_until_the_next_run(client):
    project, audience = new_project(client)
    url = new_test(client, "Tea", project=project)
    before = state(client, url)["options"]
    post(client, f"/a/{audience}", **(WHO | {"facts": "Nine of ten drink coffee."}))
    now = state(client, url)
    assert now["changed"]
    assert now["options"] == before
    post(client, f"{url}/run")
    assert not state(client, url)["changed"]
    assert "Nine of ten drink coffee." in client.crowd.forecasts[-1]


def test_the_same_people_answer_every_test_in_a_project(client):
    project, _ = new_project(client)
    first, second = (state(client, new_test(client, words, project=project)) for words in ("Tea", "Chai"))
    assert first["people"] == second["people"]
    assert sum("realistic, distinct person" in p for p in client.crowd.prompts) == 1


def test_one_person_can_be_swapped(client):
    _, audience = new_project(client)
    before = post(client, f"/a/{audience}/people").json["people"]
    after = post(client, f"/a/{audience}/people/p3").json["people"]
    assert [p["name"] for p in after if p["id"] == "p3"] == ["Newcomer"]
    assert [p for p in after if p["id"] != "p3"] == [p for p in before if p["id"] != "p3"]
    assert next(p["age"] for p in after if p["id"] == "p3") == next(p["age"] for p in before if p["id"] == "p3")


def test_two_audiences_are_asked_separately(client):
    project, first = new_project(client)
    second = post(client, f"/project/{project}/audiences", **(WHO | {"audience": "Students"})).json["id"]
    url = blank(client, project)
    post(client, f"{url}/brief", audiences=f"{first},{second}")
    post(client, f"{url}/options", words="Tea")
    post(client, f"{url}/run")
    assert [state(client, url, i)["audience"] for i in (0, 1)] == ["Commuters", "Students"]
    assert all(state(client, url, i)["options"][0]["done"] for i in (0, 1))
    name = state(client, url)["options"][0]["name"]
    post(client, f"{url}/options/{name}/real", yes="30", saw="100", audience=second)
    assert [state(client, url, i)["options"][0]["real"] for i in (0, 1)] == [None, 30]


def test_real_results_teach_later_forecasts_but_never_their_own(client):
    project, _ = new_project(client)
    url = new_test(client, "Tea for $2", project=project)
    name = state(client, url)["options"][0]["name"]
    post(client, f"{url}/options/{name}/real", yes="71", saw="100")
    assert state(client, url)["options"][0]["in_100"] == 50  # a finished forecast stays what it was
    before = len(client.crowd.forecasts)
    post(client, f"{url}/run")
    assert len(client.crowd.forecasts) == before
    new_test(client, "Chai for $2", project=project)
    assert "Tea for $2 -> 71%" in client.crowd.forecasts[-2]  # the last one asks for feelings
    new_test(client, "Mate for $2")
    assert "71%" not in client.crowd.forecasts[-1]


def test_a_project_learns_only_what_two_tests_show(client):
    project, _ = new_project(client)
    first = new_test(client, "Tea", project=project)
    assert library.project(project)["learned"] is None
    new_test(client, "Chai", project=project)
    points = library.project(project)["learned"]["points"]
    assert [p["point"] for p in points] == ["Low prices win."]
    assert first.split("/")[-1] in points[0]["tests"]
    assert "Low prices win." in client.get(f"/project/{project}").get_data(as_text=True)


def test_a_link_becomes_a_picture(client, monkeypatch):
    monkeypatch.setattr(web.capture, "page", lambda link: ("example.com pricing.png", png().getvalue()))
    url = blank(client)
    assert seen(post(client, f"{url}/options", words="https://example.com/pricing").json)["options"][0]["label"] == "example.com/pricing"


def test_a_test_starts_from_the_dashboard_with_one_version_per_line(client):
    project, audience = new_project(client)
    url = post(client, f"/project/{project}/show", words="Tea\n\n  Chai  \n").json["url"]
    now = state(client, url)
    assert [o["words"] for o in now["options"]] == ["Tea", "Chai"]
    assert now["brief"]["audiences"] == [audience]
    assert client.crowd.prompts == []


def test_a_dashboard_start_that_fails_leaves_nothing_behind(client):
    project, _ = new_project(client)
    for sent in ({"words": " "}, {"words": "\n".join("abcdefg")}, {"words": "Tea\nhttps://"}):
        assert post(client, f"/project/{project}/show", **sent).status_code == 400
    assert library.tests(project) == []


@pytest.mark.parametrize("link", ["https://", "http://:80", "https://x.invalid:99999"])
def test_an_address_that_cannot_work_is_refused(client, link):
    assert post(client, f"{blank(client)}/options", words=link).status_code == 400


def test_code_can_run_a_test_and_read_the_result(client):
    _, audience = new_project(client)
    reply = client.post("/api/tests", json={"audience": audience, "options": ["Tea", "Chai"]})
    wait()
    assert reply.status_code == 202
    result = client.get(f"/api/tests/{reply.json['test']}").json
    assert result["status"] == "done"
    assert [o["in_100"] for o in result["audiences"][0]["options"]] == [50, 50]


def test_code_gets_told_what_is_wrong(client):
    _, audience = new_project(client)
    for wrong in ({"audience": "nobody", "options": ["Tea"]}, {"audience": audience, "options": []}, {"audience": audience, "options": ["Tea"], "action": "dance"}):
        assert client.post("/api/tests", json=wrong).status_code == 400
    assert client.post("/api/tests", data="{}").status_code == 400


def test_a_test_from_before_projects_moves_in_with_its_people_and_answers(client):
    url = new_test(client, "Tea")
    path = proj.PROJECTS_DIR / url.split("/")[-1]
    now = state(client, url)
    proj.write_json(path / "brief.json", {"name": "Tea", "action": "buy", **{k: now[k] for k in ("audience", "age_min", "age_max")}})
    proj.write_json(path / "personas.json", now["people"])
    (path / "crowds.json").unlink()
    library.adopt_strays()
    moved = state(client, url)
    assert moved["options"][0]["done"]
    assert moved["people"] == now["people"]
    library.adopt_strays()
    assert len(library.projects()) == 2  # running it twice changes nothing


def test_a_deleted_project_takes_its_tests_and_audiences_but_stays_on_disk(client):
    project, audience = new_project(client)
    url = new_test(client, "Tea", project=project)
    client.post(f"/project/{project}/delete")
    assert [client.get(page).status_code for page in (url, f"/project/{project}", f"/a/{audience}")] == [404] * 3
    assert len(list((proj.PROJECTS_DIR / ".trash").iterdir())) == 3


def test_stopping_keeps_what_is_finished(client, monkeypatch):
    url = blank(client)
    post(client, f"{url}/options", words="Tea")

    def run_until_stopped(path, ask, forecaster, on_progress):
        client.post(f"{url}/stop")
        on_progress(1, 5)
        raise AssertionError("went on after stop")

    monkeypatch.setattr(exp, "run", run_until_stopped)
    post(client, f"{url}/run")
    assert state(client, url)["run"]["state"] == "idle"


def test_a_running_test_cannot_be_changed_but_can_be_renamed(client):
    url = new_test(client, "Tea")
    web.runs[url.split("/")[-1]] = {"state": "running"}
    assert post(client, f"{url}/options", words="Chai").status_code == 400
    assert post(client, f"{url}/brief", action="click").status_code == 400
    assert post(client, f"{url}/delete").status_code == 400
    assert post(client, f"{url}/brief", name="Drinks").json["brief"]["name"] == "Drinks"


def test_a_conversation_is_kept_and_remembered(client):
    url = new_test(client, "Tea")
    name = state(client, url)["options"][0]["name"]
    post(client, f"{url}/ask", option=name, person="p1", question="Why?")
    now = seen(post(client, f"{url}/ask", option=name, person="p1", question="And at $1?").json)
    voice = next(v for v in now["options"][0]["voices"] if v["person"] == "p1")
    assert [c["question"] for c in voice["chat"]] == ["Why?", "And at $1?"]
    assert "Asked: Why?" in client.crowd.prompts[-1]
    assert post(client, f"{url}/ask", option=name, person="p1", question="").status_code == 400


def test_real_results_become_a_track_record(client):
    url = new_test(client, "Tea")
    name = state(client, url)["options"][0]["name"]
    for wrong in ({"yes": "14", "saw": "10"}, {"yes": "lots", "saw": "100"}, {"yes": "-1", "saw": "100"}):
        assert post(client, f"{url}/options/{name}/real", **wrong).status_code == 400
    assert post(client, f"{url}/options/{name}/real", yes="420", saw="1,000").status_code == 200
    assert report.track_record()["miss"] == 8
    assert client.get("/record").status_code == 200
    post(client, f"{url}/options/{name}/real", yes="", saw="")
    assert report.track_record()["tests"] == []


def test_a_close_call_is_never_counted_as_picking_the_winner(client):
    url = new_test(client, "Tea", "Chai")
    for option, value in zip(state(client, url)["options"], ("50", "20"), strict=True):
        post(client, f"{url}/options/{option['name']}/real", yes=value, saw="100")
    assert report.track_record()["compared"] == 0


def test_real_visitors_settle_a_test(client):
    url = new_test(client, "Tea", "Chai")
    tea, chai = (o["name"] for o in state(client, url)["options"])
    assert state(client, url)["check"] is None
    post(client, f"{url}/options/{tea}/real", yes="2", saw="20")
    early = state(client, url)
    assert early["options"][0]["real"] is None and early["options"][0]["counts"] == [2, 20]  # too few to judge by
    assert report.track_record()["tests"] == [] and early["check"]["more"] != 0
    post(client, f"{url}/options/{tea}/real", yes="20", saw="1000")
    settled = post(client, f"{url}/options/{chai}/real", yes="70", saw="1000").json["crowds"][0]["check"]
    assert (settled["best"], settled["more"]) == (chai, 0)
    assert settled["chances"][chai] > 95


def test_the_crowd_acts_out_launches_only_when_there_is_something_to_compare(client):
    assert state(client, new_test(client, "Tea"))["launches"] == []
    rows = state(client, new_test(client, "Tea", "Chai"))["launches"]
    assert len(rows) == 10 and all(0 <= share <= 100 for row in rows for share in row.values())


def test_a_deleted_test_leaves_the_list_but_stays_on_disk(client):
    url = new_test(client, "Tea")
    client.post(f"{url}/delete")
    assert client.get(url).status_code == 404
    assert len(list((proj.PROJECTS_DIR / ".trash").iterdir())) == 1


def test_running_out_of_usage_is_explained(client, monkeypatch):
    def limited(*_):
        raise llm.QuotaExhausted("resets 1:30am")

    monkeypatch.setattr(exp, "make_forecaster", lambda *_: limited)
    assert "resets 1:30am" in state(client, new_test(client, "Tea"))["run"]["error"]


def test_words_are_shown_as_words_not_as_html(client):
    url = new_test(client, "<script>alert(1)</script>")
    for page in (url, f"{url}/report", "/"):
        assert "<script>alert(1)" not in client.get(page).get_data(as_text=True)


@pytest.mark.parametrize("raw", ["1: 2.0\n2: 4.5", "1. 2.0\n2. 4.5", "**1:** 2\n**2:** 4.5", "1) 2\n2) 4.5"])
def test_ratings_are_read_however_the_model_punctuates_them(raw):
    assert llm.rate_sentences(lambda *_: raw, ["Maybe.", "Yes."]) == [2.0, 4.5]


@pytest.mark.parametrize("raw", ["1: 2.0", "2: 2.0\n1: 4.0", "1: 2.0\n2: 9.0", "2.0\n4.5"])
def test_ratings_that_are_missing_shuffled_or_out_of_range_are_refused(raw):
    with pytest.raises(ValueError):
        llm.rate_sentences(lambda *_: raw, ["Maybe.", "Yes."])


def test_every_project_gets_its_own_colour_and_it_can_be_changed(client):
    ids = [new_project(client, name)[0] for name in ("Tea", "Chai", "Mate")]
    assert len({library.project(id_)["tint"] for id_ in ids}) == 3
    post(client, f"/project/{ids[0]}", name="Tea", tint="rose")
    assert library.project(ids[0])["tint"] == "rose"
    post(client, f"/project/{ids[0]}", name="Tea", tint="<script>")
    assert library.project(ids[0])["tint"] == "rose"


def test_a_project_stands_somewhere_that_fits_and_it_can_be_moved(client):
    id_, _ = new_project(client, "Weeknight meals")
    assert library.place(library.project(id_)) == "kitchen"
    post(client, f"/project/{id_}", name="Weeknight meals", place="park")
    assert library.place(library.project(id_)) == "park"
    post(client, f"/project/{id_}", name="Weeknight meals", place="the moon")
    assert library.place(library.project(id_)) == "park"


def test_every_place_is_drawn():
    drawn = (Path(__file__).parent / "static" / "places.js").read_text()
    assert all(f"  {name}: c =>" in drawn for name in library.PLACES)


def test_buying_at_a_price_goes_through_feelings_and_shows_the_ai_no_real_answers(client):
    client.crowd.felt = "1: 6, 5, 9, 1, 2, 5, 30, 9.99, 4.00, 5.00, 55\n2: 5, 5, 5, 1, 2, 5, 40, 3, 3, 3, 50"
    now = state(client, new_test(client, "Oat milk, $9.99", "Oat milk, $8.99"))
    assert all(o["done"] and o["felt"] and o["in_100"] < 40 for o in now["options"])
    shares = [f"{100 * share:.0f}%" for _, share in library.known_crowds()["groceries"]["results"]]
    asked = [p for p in client.crowd.forecasts if "how strongly the crowd as a whole feels" in p]
    assert len(asked) == 2 and not any("really said yes to other things" in p for p in client.crowd.forecasts)
    assert all(thing in p for p in asked for thing in library.everyday()) and not any(f"-> {s}" in p for p in asked for s in shares)


def test_without_a_price_or_a_purchase_the_plain_forecast_is_used(client):
    assert not any(o["felt"] for o in state(client, new_test(client, "Bike service"))["options"])
    client.crowd.forecasts.clear()
    now = state(client, new_test(client, "Oat milk, $4.99", action="click"))
    assert now["options"][0]["in_100"] == 50 and len(client.crowd.forecasts) == 1


def test_better_versions_run_against_the_best_one(client):
    url = new_test(client, "Tea", "Chai")
    post(client, f"{url}/run")
    wait()
    made = post(client, f"{url}/better").json["url"]
    wait()
    after = state(client, made)
    assert [o["label"] for o in after["options"]][1:] == ["A new idea", "Another idea"]
    assert all(o["in_100"] is not None for o in after["options"]) and len(state(client, url)["options"]) == 2


def test_only_tested_words_can_be_rewritten(client):
    url = blank(client)
    post(client, f"{url}/options", words="Tea")
    assert post(client, f"{url}/better").status_code == 400


def test_a_copied_test_keeps_its_answers_but_not_real_results(client):
    url = new_test(client, "Tea", "Chai")
    post(client, f"{url}/run")
    wait()
    name = state(client, url)["options"][0]["name"]
    post(client, f"{url}/options/{name}/real", saw=100, yes=20)
    copy = state(client, post(client, f"{url}/copy").json["url"])
    assert copy["brief"]["name"].endswith("(copy)")
    assert [o["in_100"] for o in copy["options"]] == [o["in_100"] for o in state(client, url)["options"]]
    assert all(o["real"] is None for o in copy["options"])
