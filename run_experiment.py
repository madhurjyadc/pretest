"""Run DLR and SSR for every screenshot x persona in a project.

Usage: python run_experiment.py projects/<name>
Safe to stop and re-run: finished calls are kept in results.json and skipped.
"""

import sys
from pathlib import Path

import numpy as np
from dotenv import load_dotenv

import llm
import project as proj
from anchors import ANCHOR_SETS
from llm import ClaudeCode, Gemini, QuotaExhausted
from ssr import mean_intent, opening_sentence, score_response

VISION_BACKEND = "claude-code"  # "claude-code" (your Claude subscription) or "gemini"
VISION_MODEL = "haiku"  # with the gemini backend, e.g. "gemini-3.8-flash"
METHOD = "v2"  # bump when the reaction prompt or scoring changes, so old answers never mix in
MODEL_ID = f"{VISION_BACKEND}:{VISION_MODEL}:{METHOD}"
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


def make_personas(project_dir, ask):
    brief = proj.read_json(project_dir / "brief.json", {})
    skeletons = proj.persona_skeletons(int(brief["age_min"]), int(brief["age_max"]))
    personas = llm.flesh_out_personas(ask, brief, skeletons)
    proj.write_json(project_dir / "personas.json", personas)
    return personas


def run(project_dir, ask, embedder, on_progress=lambda done, total: None):
    brief = proj.read_json(project_dir / "brief.json", {})
    personas = proj.read_json(project_dir / "personas.json", [])
    results_path = project_dir / "results.json"
    results = proj.read_json(results_path, {})
    anchors = anchor_vectors(embedder)

    jobs = [(img, persona) for img in proj.screenshots(project_dir) for persona in personas]
    for done, (img, persona) in enumerate(jobs):
        on_progress(done, len(jobs))
        record = results.setdefault(
            proj.record_key(img, persona, MODEL_ID),
            {"screenshot": img.name, "persona_id": persona["id"], "model": MODEL_ID},
        )
        image, mime = img.read_bytes(), proj.IMAGE_TYPES[img.suffix.lower()]

        if "dlr_raw" not in record:
            record["dlr_raw"], record["dlr_rating"] = llm.direct_rating(
                ask, image, mime, persona, brief["action"]
            )
            proj.write_json(results_path, results)
        if "ssr_text" not in record:
            record["ssr_text"] = llm.reaction(ask, image, mime, persona, brief["action"])
            proj.write_json(results_path, results)
        if "ssr_pmf" not in record:
            pmf = None
            if record["ssr_text"]:
                decision = opening_sentence(record["ssr_text"])
                pmf = score_response(embedder.embed([decision])[0], anchors)
            record["ssr_pmf"] = None if pmf is None else pmf.round(4).tolist()
            record["ssr_mean"] = None if pmf is None else round(mean_intent(pmf), 3)
            proj.write_json(results_path, results)
    on_progress(len(jobs), len(jobs))


if __name__ == "__main__":
    import report

    project_dir = Path(sys.argv[1])
    try:
        run(project_dir, *make_backends(), lambda d, t: print(f"{d}/{t}", flush=True))
    except QuotaExhausted:
        sys.exit("Daily free-tier quota used up (resets at midnight Pacific). Finished work is saved; re-run then.")
    (project_dir / "report.html").write_text(report.build_html(project_dir))
    print(f"Wrote {project_dir / 'report.html'}")
