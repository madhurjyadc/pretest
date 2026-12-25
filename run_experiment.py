"""Ask a crowd about every option in a project: forecasts, reactions, ratings and reasons.

Usage: python run_experiment.py projects/<name>
The command line also adds the paper's DLR and SSR scores, which the app does not show.
Safe to stop and re-run: finished calls are kept in results.json and skipped.
"""

import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from dotenv import load_dotenv

import library
import llm
import project as proj
import spending
from anchors import ANCHOR_SETS
from llm import ClaudeAPI, ClaudeCode, Gemini, QuotaExhausted
from odds import STRETCH, TAUGHT, sharpen
from ssr import mean_intent, minds_to_change, opening_sentence, score_response

VISION_BACKEND = "claude-code"  # "claude-code" (your Claude subscription) or "gemini"
VISION_MODEL = "haiku"  # with the gemini backend, e.g. "gemini-3.8-flash"
METHOD = "v2"  # bump when the reaction prompt or scoring changes, so old answers never mix in
MODEL_ID = f"{VISION_BACKEND}:{VISION_MODEL}:{METHOD}"
FORECAST_MODEL = "opus"  # one call per image; smaller models were clearly less accurate
FORECAST_ID = f"claude-code:{FORECAST_MODEL}:share-v2"
PAID_MODELS = {"haiku": ("claude-haiku-5-5", "low"), "opus": ("claude-opus-5-6", "medium")}  # exact name, effort
WORKERS = 4
EMBED_MODEL = "gemini-embedding-001"
REQUEST_DELAY_S = 6.5
ANCHOR_CACHE = Path(__file__).parent / "anchor_embeddings.npz"

load_dotenv(Path(__file__).parent / ".env")


def make_backends():
    """Returns (ask, embedder). Embeddings always come from Gemini."""
    gemini = Gemini(VISION_MODEL, EMBED_MODEL, REQUEST_DELAY_S)
    if VISION_BACKEND == "claude-code":
        return ClaudeCode(VISION_MODEL).ask, gemini
    return gemini.ask, gemini


def _claude(model, who):
    """Claude on the owner's own plan, or on the paid API once .env has a key. who is the account that pays.

    Saved answers keep the same names either way, so switching does not ask everything again.
    """
    if not spending.paid():
        return ClaudeCode(model).ask
    exact, effort = PAID_MODELS[model]
    return ClaudeAPI(exact, effort, lambda: spending.check(who), lambda dollars: spending.note(who, dollars)).ask


def make_asker(who=None):
    """The crowd's voice. Only the Gemini backend needs an API key."""
    return _claude(VISION_MODEL, who) if VISION_BACKEND == "claude-code" else make_backends()[0]


def make_forecaster(who=None):
    return _claude(FORECAST_MODEL, who)


def make_writer(who=None):
    """Who writes new versions of what was tested."""
    return _claude(FORECAST_MODEL, who)


def past_for(img, brief):
    """[(what, share)] of real results that may teach a forecast. Never the option's own."""
    test = img.parent.parent.name
    return [
        (r["what"], r["in_100"] / 100) for r in brief.get("past", [])
        if r["action"] == brief["action"] and r["audience"] == brief["id"] and (r["test"], r["option"]) != (test, img.name)
    ]


def known_for(brief):
    """[(what, share)] of the real crowd that comes with Pretest and was asked this kind of question."""
    kind = library.known_crowds().get(brief.get("alike"), {})
    return [tuple(result) for result in kind.get("results", [])]


def shown_share(results, img, brief):
    """The forecast as people see it, or None before there is one."""
    share = results.get(forecast_key(img, brief), {}).get("share")
    return None if share is None else sharpen(share, TAUGHT if brief.get("alike") else STRETCH)


def forecast_key(img, brief):
    """Changes when the picture, the audience, what is known about it, the situation or the action change."""
    asked = {"audience": brief["audience"], "ages": [brief["age_min"], brief["age_max"]], "action": brief["action"]}
    known = {"situation": brief.get("situation"), "facts": brief.get("facts"), "past": past_for(img, brief), "alike": brief.get("alike")}
    return proj.record_key(img, asked | {key: value for key, value in known.items() if value}, FORECAST_ID)


def reaction_key(img, persona, brief):
    asked = {"persona": persona, "action": brief["action"], "situation": brief.get("situation", "")}
    return proj.record_key(img, asked, MODEL_ID)


def why_key(img, texts):
    return f"why|{proj.short_hash(img.read_bytes())}|{proj.short_hash(chr(10).join(texts).encode())}"


def anchor_vectors(embedder):
    """Embed the 30 anchors once. Re-embed only if an anchor's text or the model changes."""
    texts = [text for anchor_set in ANCHOR_SETS for text in anchor_set]
    key = np.array([*texts, EMBED_MODEL])
    if ANCHOR_CACHE.exists():
        cached = np.load(ANCHOR_CACHE)
        if np.array_equal(cached["key"], key):
            return cached["vecs"]
    vecs = embedder.embed(texts).reshape(len(ANCHOR_SETS), 5, -1)
    tmp = ANCHOR_CACHE.with_suffix(".tmp.npz")
    np.savez(tmp, vecs=vecs, key=key)
    tmp.replace(ANCHOR_CACHE)
    return vecs


def make_people(audience_id, ask):
    """Ten new people for an audience."""
    audience = library.audience(audience_id)
    skeletons = proj.persona_skeletons(int(audience["age_min"]), int(audience["age_max"]))
    return library.save_audience(audience_id, people=llm.flesh_out_personas(ask, audience, skeletons))


def swap_person(audience_id, person_id, ask):
    """Someone else of the same age and budget takes this person's place."""
    audience = library.audience(audience_id)
    old = next(p for p in audience["people"] if p["id"] == person_id)
    skeleton = {key: old[key] for key in ("id", "age", "budget", "skepticism")}
    besides = [f"{p['name']}, {p['occupation']}" for p in audience["people"]]
    new = llm.flesh_out_personas(ask, audience, [skeleton], besides)[0]
    people = library.audience(audience_id)["people"]
    return library.save_audience(audience_id, people=[new if p["id"] == person_id else p for p in people])


def run(project_dir, ask, forecaster, on_progress=lambda done, total: None):
    """Everything the app shows. Answers are saved one by one, so a page can show them live.

    on_progress may raise to stop early: answers already on their way are waited for, no new ones start.
    """
    test = proj.read_json(project_dir / "brief.json", {})
    for id_ in test["audiences"]:
        if (audience := library.audience(id_)) and not audience["people"]:
            make_people(id_, ask)
    results_path = project_dir / "results.json"
    results = proj.read_json(results_path, {})
    images = proj.screenshots(project_dir)
    lock = threading.Lock()

    def save(key, record):
        with lock:
            results[key] = results.get(key, {}) | record
            proj.write_json(results_path, results)

    def alike(audience):
        """The kind of real crowd this test can learn from. One question for all versions, so they stay comparable."""
        kinds = {name: k["about"] for name, k in library.known_crowds().items() if k["action"] == test["action"]}
        if not kinds or not images:
            return None
        key = proj.record_key(images[0], {"audience": audience["audience"], "action": test["action"]}, "alike-1")
        if key not in results:
            mime = proj.IMAGE_TYPES[images[0].suffix.lower()]
            save(key, {"alike": llm.same_kind(ask, images[0].read_bytes(), mime, audience["audience"], test["action"], kinds)})
        return results[key]["alike"]

    audiences = [audience for id_ in test["audiences"] if (audience := library.audience(id_))]
    library.freeze(project_dir, library.real_results(test["project"]), {a["id"]: alike(a) for a in audiences})
    briefs = [test | crowd for crowd in library.crowds(project_dir)]

    def forecast(img, brief):
        audience = f"{brief['audience']}, ages {brief['age_min']} to {brief['age_max']}"
        if brief.get("situation"):
            audience += f". The situation: {brief['situation']}"
        share = llm.forecast_share(
            forecaster, img.read_bytes(), proj.IMAGE_TYPES[img.suffix.lower()], audience, brief["action"],
            brief.get("facts", ""), past_for(img, brief) + known_for(brief),
        )
        save(forecast_key(img, brief), {"screenshot": img.name, "model": FORECAST_ID, "share": share})

    def react(img, persona, brief):
        text = llm.reaction(
            ask, img.read_bytes(), proj.IMAGE_TYPES[img.suffix.lower()], persona, brief["action"], brief.get("situation", "")
        )
        save(
            reaction_key(img, persona, brief),
            {"screenshot": img.name, "persona_id": persona["id"], "model": MODEL_ID, "ssr_text": text},
        )

    def explain(img, brief):
        texts = [results[reaction_key(img, p, brief)]["ssr_text"] for p in brief["people"]]
        if why_key(img, texts) not in results:
            save(why_key(img, texts), llm.explain(ask, texts, brief["action"]))

    def out_of_step(img, brief):
        """The people whose answer has to change for the ten to match the forecast. None once it is summed up."""
        answers = {p["id"]: results[reaction_key(img, p, brief)] for p in brief["people"]}
        if why_key(img, [a["ssr_text"] for a in answers.values()]) in results:
            return []
        doubt = ["low", "medium", "high"]
        panel = [(p["id"], answers[p["id"]]["rating"], doubt.index(p["skepticism"])) for p in brief["people"]]
        changes = minds_to_change(shown_share(results, img, brief), panel)
        return [(img, p, brief, changes[p["id"]]) for p in brief["people"] if p["id"] in changes]

    def ask_again(img, persona, brief, would):
        key = reaction_key(img, persona, brief)
        text = llm.reaction_as(
            ask, img.read_bytes(), proj.IMAGE_TYPES[img.suffix.lower()], persona, brief["action"], would, brief.get("situation", "")
        )
        save(key, {"first_text": results[key]["ssr_text"], "ssr_text": text, "rating": 4 if would else 2})

    jobs = [(forecast, (img, brief)) for brief in briefs for img in images if forecast_key(img, brief) not in results]
    # Person by person, so every option gets its first answers early.
    jobs += [
        (react, (img, p, brief)) for brief in briefs for p in brief["people"] for img in images
        if "ssr_text" not in results.get(reaction_key(img, p, brief), {})
    ]
    total = len(jobs) + 1
    on_progress(0, total)
    with ThreadPoolExecutor(WORKERS) as pool:
        waiting = [pool.submit(job, *args) for job, args in jobs]
        try:
            for done, future in enumerate(as_completed(waiting), 1):
                future.result()
                on_progress(done, total)
        except Exception:
            pool.shutdown(cancel_futures=True)
            raise

        for brief in briefs:
            keys = [reaction_key(img, p, brief) for img in images for p in brief["people"]]
            unrated = [key for key in keys if "rating" not in results[key]]
            if unrated:
                ratings = llm.rate_sentences(ask, [opening_sentence(results[key]["ssr_text"]) for key in unrated])
                for key, rating in zip(unrated, ratings, strict=True):
                    save(key, {"rating": rating})
        turns = [pool.submit(ask_again, *turn) for brief in briefs for img in images for turn in out_of_step(img, brief)]
        for future in turns:
            future.result()
        reasons = [pool.submit(explain, img, brief) for brief in briefs for img in images]
        for future in reasons:
            future.result()
    on_progress(total, total)


def add_paper_scores(project_dir, ask, embedder):
    """The paper's two methods, kept for research: a direct 1 to 5 rating (DLR) and SSR."""
    test = proj.read_json(project_dir / "brief.json", {})
    briefs = [test | crowd for crowd in library.crowds(project_dir)]
    results_path = project_dir / "results.json"
    results = proj.read_json(results_path, {})
    anchors = anchor_vectors(embedder)
    for img in proj.screenshots(project_dir):
        for brief, persona in ((b, p) for b in briefs for p in b["people"]):
            record = results[reaction_key(img, persona, brief)]
            if "dlr_raw" not in record:
                record["dlr_raw"], record["dlr_rating"] = llm.direct_rating(
                    ask, img.read_bytes(), proj.IMAGE_TYPES[img.suffix.lower()], persona, brief["action"]
                )
            if "ssr_pmf" not in record:
                pmf = score_response(embedder.embed([opening_sentence(record.get("first_text", record["ssr_text"]))])[0], anchors)
                record["ssr_pmf"], record["ssr_mean"] = pmf.round(4).tolist(), round(mean_intent(pmf), 3)
            proj.write_json(results_path, results)


if __name__ == "__main__":
    import report

    project_dir = Path(sys.argv[1])
    asker, embedder = make_backends()
    try:
        run(project_dir, asker, make_forecaster(), lambda d, t: print(f"{d}/{t}", flush=True))
        add_paper_scores(project_dir, asker, embedder)
    except QuotaExhausted as e:
        sys.exit(f"Usage limit reached: {e}. Finished work is saved; run again later to continue.")
    (project_dir / "report.html").write_text(report.build_html(project_dir))
    print(f"Wrote {project_dir / 'report.html'}")
