"""Signing in, and that nobody ever sees someone else's work."""

import pytest
from authlib.integrations.flask_client import OAuthError

import accounts
import app as web
import library
import project as proj
from test_app import FakeCrowd, exp, new_project, new_test, post, state

ADA = {"login": "google:1", "name": "Ada", "email": "Ada@example.com"}
BOB = {"login": "github:2", "name": "Bob", "email": None}
PAGE = {"Accept": "text/html"}


class FakeProvider:
    """Google or GitHub, without the internet. `person` is who comes back, or an error."""

    person = ADA

    def authorize_redirect(self, address):
        return web.redirect(f"https://provider.example/?back={address}")

    def authorize_access_token(self):
        if isinstance(self.person, Exception):
            raise self.person
        return self.person


@pytest.fixture
def provider(tmp_path, monkeypatch):
    fake, crowd = FakeProvider(), FakeCrowd()
    monkeypatch.setattr(proj, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(web, "runs", {})
    monkeypatch.setattr(exp, "make_asker", lambda *_: crowd)
    monkeypatch.setattr(exp, "make_writer", lambda *_: crowd)
    monkeypatch.setattr(exp, "make_forecaster", lambda *_: crowd.forecast)
    monkeypatch.setattr(accounts, "ready", ["google", "github"])
    monkeypatch.setattr(accounts.oauth, "create_client", lambda _: fake)
    monkeypatch.setattr(accounts, "who", lambda _, token: token)
    return fake


def browser(provider, person=None):
    client = web.app.test_client()
    if person:
        provider.person = person
        assert client.get("/sign-in/google/done").status_code == 302
    return client


def every_address(**ids):
    """Every address of the app as (method, url), with these ids filled in."""
    for rule in web.app.url_map.iter_rules():
        if rule.endpoint not in web.SIGNED_OUT and not rule.endpoint.startswith("outside."):
            with web.app.test_request_context():
                url = web.url_for(rule.endpoint, **{name: ids[f"{rule.rule.split('/')[1]}/{name}"] for name in rule.arguments})
            yield from ((method, url, rule) for method in rule.methods - {"HEAD", "OPTIONS"})


def ids_of(client):
    project, audience = new_project(client)
    url = new_test(client, "Tea", "Chai", project=project)
    option = state(client, url)["options"][0]["name"]
    study = post(client, f"/project/{project}/studies", kind="question", text="Tea or coffee?", choices="Tea\nCoffee").json["url"].split("/")[-1]
    slug = url.split("/")[-1]
    link = post(client, f"{url}/links", kind="result").json["id"]
    return {
        "links/id_": link, "links/comment": "c1", "join/id_": "0" * 24, "project/member": "m1",
        "project/id_": project, "a/id_": audience, "a/person": "p1", "p/slug": slug, "s/id_": study, "p/name": option,
        "api/slug": slug, "api/id_": study, "examples/key": "prices",
    }


def test_nothing_opens_without_signing_in(provider):
    ids, stranger = ids_of(browser(provider, ADA)), browser(provider)
    for method, url, _ in every_address(**ids):
        assert stranger.open(url, method=method).status_code == 401, url
        page = stranger.open(url, method=method, headers=PAGE)
        assert page.status_code == (401 if url.startswith("/api/") else 303), url


def test_nobody_reaches_someone_elses_work_through_any_address(provider):
    ada = browser(provider, ADA)
    ids, bob = ids_of(ada), browser(provider, BOB)
    before = {p: p.read_bytes() for p in proj.PROJECTS_DIR.rglob("*") if p.is_file() and "accounts" not in p.parts}
    tried = 0
    for method, url, rule in every_address(**ids):
        if rule.arguments - {"key"}:
            assert bob.open(url, method=method, data={}).status_code == 404, (method, url)
            tried += 1
    assert tried > 20
    assert before == {p: p.read_bytes() for p in before}
    for url in ("/", "/record"):
        assert ids["p/slug"] not in bob.get(url).text
        assert ids["p/slug"] in ada.get("/project/" + ids["project/id_"]).text
    asked = bob.post("/api/tests", json={"audience": ids["a/id_"], "options": ["Tea"]})
    assert asked.status_code == 400
    assert bob.post("/new", data={"project": ids["project/id_"]}).status_code == 404


def test_the_same_verified_email_is_the_same_account(provider):
    browser(provider, ADA)
    browser(provider, {"login": "github:9", "name": "ada-l", "email": "ada@example.com"})
    assert [a["logins"] for a in accounts.everyone()] == [["google:1", "github:9"]]
    browser(provider, BOB)
    browser(provider, {"login": "github:3", "name": "Also no email", "email": None})
    browser(provider, ADA)
    assert len(accounts.everyone()) == 3


def test_only_a_verified_email_is_believed():
    token = {"userinfo": {"sub": "1", "name": "Eve", "email": "ada@example.com", "email_verified": False}}
    assert accounts.who("google", token) == {"login": "google:1", "name": "Eve", "email": None}


def test_work_from_before_sign_in_goes_to_the_first_account_only(provider, monkeypatch):
    monkeypatch.setattr(accounts, "ready", [])
    project, _ = new_project(web.app.test_client(), "Old work")
    monkeypatch.setattr(accounts, "ready", ["google"])
    ada, bob = browser(provider, ADA), browser(provider, BOB)
    assert library.project(project)["owner"] == accounts.everyone()[0]["id"]
    assert ada.get(f"/project/{project}").status_code == 200
    assert bob.get(f"/project/{project}").status_code == 404


@pytest.mark.parametrize("problem", [OAuthError("access_denied"), KeyError("userinfo")])
def test_a_sign_in_that_goes_wrong_says_so_and_lets_nobody_in(provider, problem):
    provider.person = problem
    client = web.app.test_client()
    back = client.get("/sign-in/google/done")
    assert back.headers["Location"] == "/sign-in?problem=1"
    assert "didn’t work" in client.get("/sign-in?problem=1").text
    assert client.get("/", headers=PAGE).status_code == 303 and accounts.everyone() == []


@pytest.mark.parametrize(("asked", "sent"), [
    ("/project/tea", "/project/tea"), ("https://evil.example", "/"), ("//evil.example", "/"), ("/\\evil.example", "/"), ("", "/"),
])
def test_people_are_only_sent_on_to_pages_of_this_app(provider, asked, sent):
    client, here = web.app.test_client(), "http://127.0.0.1:5050"
    client.get("/sign-in/google", query_string={"next": asked}, base_url=here)
    assert client.get("/sign-in/google/done", base_url=here).headers["Location"] == sent


def test_sign_in_starts_from_the_address_the_providers_know(provider):
    start = web.app.test_client().get("/sign-in/google?next=/record", base_url="http://localhost:5050")
    assert start.headers["Location"] == "http://127.0.0.1:5050/sign-in/google?next=/record"
    gone = web.app.test_client().get("/sign-in/google", base_url="http://127.0.0.1:5050")
    assert gone.headers["Location"].endswith("back=http://127.0.0.1:5050/sign-in/google/done")


def test_signing_out_closes_the_door(provider):
    ada = browser(provider, ADA)
    assert ada.get("/", headers=PAGE).status_code == 200
    ada.post("/sign-out")
    assert ada.get("/", headers=PAGE).status_code == 303


def test_code_uses_the_accounts_own_key(provider):
    ada = browser(provider, ADA)
    ids, key, code = ids_of(ada), accounts.everyone()[0]["key"], web.app.test_client()
    assert code.get(f"/api/tests/{ids['api/slug']}", headers={"Authorization": f"Bearer {key}"}).status_code == 200
    assert code.get(f"/api/tests/{ids['api/slug']}", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert code.get("/", headers={"Authorization": f"Bearer {key}"}).status_code == 401  # the key opens the API and nothing else
    made = code.post("/api/tests", json={"audience": ids["a/id_"], "options": ["Mate"]}, headers={"Authorization": f"Bearer {key}"})
    assert made.status_code == 202
    post(ada, "/new")


def test_without_a_provider_the_app_is_open(provider, monkeypatch):
    monkeypatch.setattr(accounts, "ready", [])
    client = web.app.test_client()
    assert client.get("/", headers=PAGE).status_code == 200
    assert client.get("/sign-in/google").status_code == 404
    assert "GOOGLE_CLIENT_ID" in client.get("/sign-in").text
