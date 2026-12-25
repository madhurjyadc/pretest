"""Spreadsheets, messages to other tools, settings, money, leaving, and being on the internet."""

import gzip
import io
import json
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import anthropic
import pytest

import accounts
import app as web
import connections
import library
import llm
import prefs
import project as proj
import sheets
import spending
from test_accounts import (  # noqa: F401 - provider is a fixture
    ADA,
    BOB,
    browser,
    provider,
)
from test_app import new_project, new_test, post, state, wait


@pytest.fixture
def ada(provider):  # noqa: F811
    return browser(provider, ADA)


@pytest.fixture
def finished(ada):
    project, _ = new_project(ada)
    url = new_test(ada, "Tea", "Chai", project=project)
    post(ada, f"{url}/run")
    wait()
    return project, url


# ---------- Spreadsheets ----------
def test_a_cell_can_never_run_as_a_formula():
    out = sheets.write([["=HYPERLINK(1)", " +1", "-2", "@x", -3, None, "fine, really"]]).decode("utf-8-sig")
    assert out.strip() == "'=HYPERLINK(1),' +1,'-2,'@x,-3,,\"fine, really\""


@pytest.mark.parametrize("text", [
    "Version,Visitors,Conversions\nTea,\"1,200\",60\nChai,1100,70\n",
    "# Google Analytics\n# 2026\n\nExperiment variant;Total users;Key events;Conversion rate\nTea;1200;60;5%\nChai;1100;70;6%\n",
    "variant\tsessions\tclicks\nTea\t600\t30\nTea\t600\t30\nChai\t1100\t70\nTotal\t\t\n",
])
def test_usual_exports_are_understood(text):
    assert sheets.read_results(text.encode()) == [{"label": "Tea", "saw": 1200, "yes": 60}, {"label": "Chai", "saw": 1100, "yes": 70}]


@pytest.mark.parametrize(("data", "says"), [(b"PK\x03\x04", "isn’t a CSV"), (b"", "row of column names"), (b"Version,Colour\nTea,red", "how many people saw it"), (b"Version,Users,Clicks\nTea,x,y", "No numbers")])
def test_a_file_that_makes_no_sense_says_why(data, says):
    with pytest.raises(ValueError, match=says):
        sheets.read_results(data)


def test_rows_find_their_version_by_words_or_letter_and_never_by_guessing():
    rows = [{"label": x} for x in ("tea!", "Variant B", "Something else")]
    found, lost = sheets.match(rows, [("1.png", "Tea"), ("2.png", "Chai")])
    assert {k: v["label"] for k, v in found.items()} == {"1.png": "tea!", "2.png": "Variant B"} and lost == ["Something else"]


def test_real_numbers_come_in_and_results_go_out(ada, finished):
    project, url = finished
    file = lambda text: {"file": (io.BytesIO(text.encode()), "export.csv")}
    now = ada.post(f"{url}/import", data=file("Version,Visitors,Conversions\nTea,1000,60\nCoffee,10,1\n")).json
    assert now["matched"] == 1 and now["lost"] == ["Coffee"] and [o["counts"] for o in now["crowds"][0]["options"] if o["label"] == "Tea"] == [[60, 1000]]
    assert "more conversions" in ada.post(f"{url}/import", data=file("Version,Visitors,Conversions\nTea,10,60\n")).json["error"]
    for page in (f"{url}/results.csv", f"/project/{project}/results.csv"):
        reply = ada.get(page)
        assert reply.mimetype == "text/csv" and "Tea" in reply.text and "1000,60" in reply.text


# ---------- Other tools ----------
@pytest.mark.parametrize("address", [
    "http://hooks.slack.com/services/x", "https://hooks.slack.com.evil.com/x", "https://hooks.slack.com:8080/x", "https://a@hooks.slack.com/x",
    "https://127.0.0.1/x", "https://discord.com/login", "", "https://[x",
])
def test_messages_only_ever_go_to_known_tools(address):
    assert connections.tool(address) is None
    with pytest.raises(ValueError, match="isn’t a Slack"):
        connections.tell(address, "Hi", "/")


def test_a_finished_run_tells_slack_and_a_broken_address_spoils_nothing(ada, finished, monkeypatch):
    project, url = finished
    sent = []
    monkeypatch.setattr(connections.requests, "post", lambda to, **kw: sent.append((to, kw)) or SimpleNamespace(status_code=404 if len(sent) > 1 else 200))
    assert post(ada, f"/project/{project}", news="https://example.com/x").status_code == 400
    assert "news" not in post(ada, f"/project/{project}", news="https://hooks.slack.com/services/a/b").json
    post(ada, f"/project/{project}/studies", kind="question", text="<!channel> tea?", choices="Tea\nCoffee")
    wait()
    assert "&lt;!channel&gt; tea?: " in sent[0][1]["json"]["text"] and "/s/" in sent[0][1]["json"]["text"] and sent[0][1]["allow_redirects"] is False
    post(ada, f"{url}/run")
    wait()
    assert state(ada, url)["run"]["state"] == "done"
    assert "didn’t accept" in post(ada, f"/project/{project}/news/try").json["error"]


def test_code_can_ask_questions_too(ada):
    _, audience = new_project(ada)
    made = ada.post("/api/studies", json={"audience": audience, "kind": "question", "text": "Tea or coffee?", "choices": ["Tea", "Coffee"]})
    assert made.status_code == 202
    wait()
    done = ada.get(f"/api/studies/{made.json['study']}").json
    assert done["status"] == "done" and [a["answer"] for a in done["audiences"][0]["answers"]] == ["Tea", "Coffee"]
    assert ada.post("/api/studies", data="{}").status_code == 400
    assert ada.post("/api/studies", json={"audience": audience, "kind": "magic"}).status_code == 400


# ---------- Settings ----------
def test_settings_are_kept_per_person_and_nonsense_is_ignored(provider, ada):  # noqa: F811
    saved = post(ada, "/account/prefs", theme="dark", accent="<b>", currency="₹", owner="x").json
    assert saved["theme"] == "dark" and saved["accent"] == "ink" and saved["currency"] == "₹" and "owner" not in saved
    assert 'data-theme="dark"' in ada.get("/").text
    bob = browser(provider, BOB)
    assert 'data-theme="light"' in bob.get("/").text


def test_settings_work_without_signing_in(provider, monkeypatch):  # noqa: F811
    monkeypatch.setattr(accounts, "ready", [])
    client = browser(provider)
    post(client, "/account/prefs", order="name", action="click")
    assert prefs.of(None)["order"] == "name" and client.get("/account").status_code == 200
    project, _ = new_project(client)
    url = client.post("/new", data={"project": project}).headers["Location"]
    assert client.get(f"{url}/state").json["brief"]["action"] == "click"


def test_settings_clicked_at_the_same_moment_are_all_kept(provider):  # noqa: F811
    ada = accounts.welcome(ADA)
    clicks = [{"theme": "dark"}, {"accent": "blue"}, {"size": "large"}, {"corners": "soft"}, {"space": "tight"}, {"home": "list"}] * 5
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda sent: prefs.save(ada, sent), clicks))
    kept = prefs.of(accounts.account(ada["id"]))
    assert all(kept[k] == v for click in clicks for k, v in click.items())


def test_a_project_decides_how_sure_a_winner_has_to_be(ada, finished):
    project, _ = finished
    post(ada, f"/project/{project}", sure="90", brand="Acme", hide="1")
    assert library.sure(project) == 90 and library.project(project)["brand"] == {"name": "Acme", "hide": True}
    post(ada, f"/project/{project}", sure="1")
    assert library.sure(project) == 90 and library.project(project)["name"]


def test_someone_in_an_audience_can_be_rewritten(ada, finished):
    _, url = finished
    audience = state(ada, url)["audiences"][0]["id"]
    one = library.audience(audience)["people"][0]["id"]
    people = post(ada, f"/a/{audience}/people/{one}/edit", name="Mina", occupation="nurse", age="41", traits="Calm").json["people"]
    assert people[0]["name"] == "Mina" and people[0]["age"] == 41 and people[0]["budget"] and len(people) == 10
    assert post(ada, f"/a/{audience}/people/{one}/edit", name="", occupation="x", age="4").status_code == 400


# ---------- Money ----------
def test_only_the_owner_uses_the_personal_plan(provider, ada):  # noqa: F811
    bob = browser(provider, BOB)
    project, _ = new_project(bob)
    assert "personal AI plan" in post(bob, f"/project/{project}/studies", kind="question", text="Tea?", choices="Yes\nNo").json["error"]
    assert library.studies(project) == []


def test_everyone_has_a_monthly_limit_with_a_paid_key(provider, ada, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("PRETEST_LIMIT_PERSON", "2")
    bob = browser(provider, BOB)
    project, _ = new_project(bob)
    ask = lambda: post(bob, f"/project/{project}/studies", kind="question", text="Tea?", choices="Yes\nNo")
    assert ask().status_code == 200
    wait()
    spending.note(accounts.welcome(BOB)["id"], 2.5)
    assert "this month’s tests" in ask().json["error"]
    spending.check(accounts.welcome(ADA)["id"])  # Ada still has hers
    monkeypatch.setenv("PRETEST_LIMIT_TOTAL", "2")
    with pytest.raises(spending.OverLimit, match="spending limit"):
        spending.check(accounts.welcome(ADA)["id"])


def test_a_paid_answer_is_checked_before_and_counted_after(monkeypatch):
    heard, asked = [], {}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    claude = llm.ClaudeAPI("claude-opus-5-6", "medium", lambda: heard.append("check"), heard.append)
    answer = SimpleNamespace(usage=SimpleNamespace(input_tokens=1000, output_tokens=100), stop_reason="end_turn", content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=" 35% ")])
    monkeypatch.setattr(claude.client.beta.messages, "create", lambda **kw: asked.update(kw) or answer)
    assert claude.ask("You forecast", "How many?", b"png", "image/png") == "35%"
    assert heard == ["check", pytest.approx(0.006)] and asked["fallbacks"] == "default" and asked["messages"][0]["content"][0]["type"] == "image"
    answer.stop_reason = "refusal"
    with pytest.raises(RuntimeError, match="declined"):
        claude.ask("x", "y")
    def broken(**_):
        raise anthropic.APIConnectionError(request=None)
    monkeypatch.setattr(claude.client.beta.messages, "create", broken)
    with pytest.raises(RuntimeError, match="reached"):
        claude.ask("x", "y")


def test_one_person_cannot_start_everything_at_once(ada, monkeypatch):
    project, _ = new_project(ada)
    who = accounts.welcome(ADA)["id"]
    for i in range(web.AT_ONCE):
        web.runs[f"x{i}"] = {"state": "running", "who": who}
    assert "still running" in post(ada, f"/project/{project}/studies", kind="question", text="Tea?", choices="Yes\nNo").json["error"]


# ---------- Your data ----------
def test_a_download_holds_your_work_and_nobody_elses(provider, ada, finished):  # noqa: F811
    project, _ = finished
    bob = browser(provider, BOB)
    new_project(bob, "Secret bank")
    pack = zipfile.ZipFile(io.BytesIO(ada.get("/account/data.zip").data))
    names = pack.namelist()
    assert f"{project}/results.csv" in names and any(n.endswith("results.json") for n in names) and not any("secret" in n.lower() for n in names)
    assert "key" not in json.loads(pack.read("account.json"))


def test_leaving_erases_everything_of_yours_and_nothing_else(provider, ada, finished):  # noqa: F811
    project, _ = finished
    bob = browser(provider, BOB)
    bobs, _ = new_project(bob, "Bob’s bank")
    trashed = new_test(ada, "Old", project=project)
    post(ada, f"{trashed}/delete")
    invite = post(bob, f"/project/{bobs}/invite").json["url"].split("/")[-1]
    ada.post(f"/join/{invite}")
    assert post(ada, "/account/delete", sure="no").status_code == 400
    assert post(ada, "/account/delete", sure="delete").json["url"] == "/sign-in"
    assert library.project(project) is None and library.project(bobs)["members"] == [] and bob.get(f"/project/{bobs}").status_code == 200
    left = [p for p in proj.PROJECTS_DIR.rglob("brief.json")]
    assert left == [] and [a["name"] for a in accounts.everyone()] == ["Bob"]
    assert not accounts.is_first(accounts.everyone()[0])  # Bob does not inherit the owner's plan


def test_a_new_key_closes_the_door_on_the_old_one(ada):
    old = accounts.everyone()[0]["key"]
    new = post(ada, "/account/key").json["key"]
    assert new != old and accounts.by_key(old) is None and accounts.by_key(new)


# ---------- On the internet ----------
def test_another_website_cannot_press_our_buttons(ada):
    assert ada.post("/projects", data={"name": "Evil"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert ada.post("/projects", data={"name": "Fine"}, headers={"Origin": "http://localhost"}).status_code == 303


def test_pages_say_what_may_run_in_them(ada):
    page = ada.get("/")
    rule = page.headers["Content-Security-Policy"]
    nonce = rule.split("'nonce-")[1].split("'")[0]
    assert page.headers["X-Content-Type-Options"] == "nosniff" and f'nonce="{nonce}"' in page.text and "frame-ancestors 'none'" in rule
    assert '<script type="module">' not in page.text


def test_online_links_are_not_opened(ada, monkeypatch):
    monkeypatch.setenv("PRETEST_URL", "https://pretest.example")
    project, _ = new_project(ada)
    assert "screenshot" in post(ada, f"/project/{project}/show", words="http://169.254.169.254/latest").json["error"]


def test_a_restart_says_which_run_it_cut_off(ada, finished):
    _, url = finished
    slug = url.split("/")[-1]
    web.runs[slug] = {"state": "running", "done": 1, "total": 9}
    web.remember_runs()
    web.runs.clear()
    web.pick_up()
    assert state(ada, url)["run"]["state"] == "error" and "restarted" in state(ada, url)["run"]["error"]
    assert post(ada, f"{url}/run").status_code == 200


def test_health_answers_without_signing_in(provider):  # noqa: F811
    assert browser(provider).get("/health").json == {"ok": True}


def test_running_lists_only_your_own(provider, ada, finished):  # noqa: F811
    assert [r["state"] for r in ada.get("/running").json] == ["done"]
    assert browser(provider, BOB).get("/running").json == []


def test_old_trash_goes_and_new_trash_stays(provider, tmp_path):  # noqa: F811
    bin_ = tmp_path / ".trash"
    (bin_ / "tea-1000").mkdir(parents=True)
    (bin_ / "projects-tea-1000.json").write_text("{}")
    (bin_ / f"chai-{int(time.time())}").mkdir()
    library.empty_trash()
    assert [p.name.split("-")[0] for p in bin_.iterdir()] == ["chai"]


def test_files_are_small_and_kept_until_one_changes(ada):
    page = ada.get("/").get_data(as_text=True)
    where = re.search(r"/static/v-\w+", page)[0]
    packed = ada.get(f"{where}/people.json", headers={"Accept-Encoding": "gzip"})
    assert "immutable" in packed.headers["Cache-Control"] and len(packed.data) < 200_000
    assert json.loads(gzip.decompress(packed.data)) == json.loads(ada.get(f"{where}/people.json").data)
    old = ada.get("/static/v-0000000000/app.css")
    assert old.status_code == 200 and old.headers["Cache-Control"] == "no-cache"
    assert ada.get(f"{where}/../app.py").status_code == 404 and ada.get(f"{where}/nothing.js").status_code == 404


def test_a_page_packed_for_the_browser_says_the_same(ada, finished):
    plain = ada.get("/record").get_data(as_text=True)
    packed = ada.get("/record", headers={"Accept-Encoding": "gzip"})
    without_nonce = [re.sub(r'nonce="[^"]+"', "", t) for t in (plain, gzip.decompress(packed.data).decode())]
    assert packed.headers["Content-Encoding"] == "gzip" and without_nonce[0] == without_nonce[1]


def test_lists_notice_every_change(ada, finished):
    """Pages remember tests that did not change. A new name and a real result both have to show at once."""
    _, url = finished
    assert "Fresh name" not in ada.get("/").get_data(as_text=True)
    post(ada, f"{url}/brief", name="Fresh name")
    assert "Fresh name" in ada.get("/").get_data(as_text=True)
    asked = "Add what really happened"
    name = state(ada, url)["options"][0]["name"]
    before = ada.get("/record").get_data(as_text=True)
    post(ada, f"{url}/options/{name}/real", yes="42", saw="100")
    assert asked not in ada.get(f"/project/{finished[0]}").get_data(as_text=True)
    assert ada.get("/record").get_data(as_text=True) != before


def test_every_file_a_page_asks_for_is_there(ada, finished):
    project, url = finished
    for page in ("/", f"/project/{project}", f"/project/{project}/settings", url, f"{url}/report", "/record", "/account"):
        asked = re.findall(r"""["'](/[^"' ]*\.(?:js|css|json|woff2))["']""", ada.get(page).get_data(as_text=True))
        assert asked and all(ada.get(a).status_code == 200 for a in asked), page
