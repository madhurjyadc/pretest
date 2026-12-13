"""Run DLR and SSR for every screenshot x persona in a project.

Usage: python run_experiment.py projects/<name>
Safe to stop and re-run: finished calls are kept in results.json and skipped.
"""

import sys
from pathlib import Path

import numpy as np
from dotenv import load_dotenv

import project as proj
from anchors import ANCHOR_SETS
from llm import Gemini, QuotaExhausted
from ssr import mean_intent, score_response

VISION_MODEL = "gemini-3.8-flash"
EMBED_MODEL = "gemini-embedding-001"
REQUEST_DELAY_S = 6.5
ANCHOR_CACHE = Path(__file__).parent / "anchor_embeddings.npz"

load_dotenv(Path(__file__).parent / ".env")


def make_gemini():
    return Gemini(VISION_MODEL, EMBED_MODEL, REQUEST_DELAY_S)


def anchor_vectors(gemini):
    """Embed the 30 anchors once. Re-embed only if an anchor's text or the model changes."""
    texts = [text for anchor_set in ANCHOR_SETS for text in anchor_set]
    key = np.array([*texts, EMBED_MODEL])
    if ANCHOR_CACHE.exists():
        cached = np.load(ANCHOR_CACHE)
        if np.array_equal(cached["key"], key):
            return cached["vecs"]
    vecs = gemini.embed(texts).reshape(len(ANCHOR_SETS), 5, -1)
    tmp = ANCHOR_CACHE.with_suffix(".tmp.npz")
    np.savez(tmp, vecs=vecs, key=key)
    tmp.replace(ANCHOR_CACHE)
    return vecs


def make_personas(project_dir, gemini):
    brief = proj.read_json(project_dir / "brief.json", {})
    skeletons = proj.persona_skeletons(int(brief["age_min"]), int(brief["age_max"]))
    personas = gemini.flesh_out_personas(brief, skeletons)
    proj.write_json(project_dir / "personas.json", personas)
    return personas


def run(project_dir, gemini, on_progress=lambda done, total: None):
    brief = proj.read_json(project_dir / "brief.json", {})
    personas = proj.read_json(project_dir / "personas.json", [])
    results_path = project_dir / "results.json"
    results = proj.read_json(results_path, {})
    anchors = anchor_vectors(gemini)

    jobs = [(img, persona) for img in proj.screenshots(project_dir) for persona in personas]
    for done, (img, persona) in enumerate(jobs):
        on_progress(done, len(jobs))
        record = results.setdefault(
            proj.record_key(img, persona),
            {"screenshot": img.name, "persona_id": persona["id"], "model": VISION_MODEL},
        )
        image, mime = img.read_bytes(), proj.IMAGE_TYPES[img.suffix.lower()]

        if "dlr_raw" not in record:
            record["dlr_raw"], record["dlr_rating"] = gemini.direct_rating(
                image, mime, persona, brief["action"]
            )
            proj.write_json(results_path, results)
        if "ssr_text" not in record:
            record["ssr_text"] = gemini.reaction(image, mime, persona, brief["action"])
            proj.write_json(results_path, results)
        if "ssr_pmf" not in record:
            pmf = None
            if record["ssr_text"]:
                pmf = score_response(gemini.embed([record["ssr_text"]])[0], anchors)
            record["ssr_pmf"] = None if pmf is None else pmf.round(4).tolist()
            record["ssr_mean"] = None if pmf is None else round(mean_intent(pmf), 3)
            proj.write_json(results_path, results)
    on_progress(len(jobs), len(jobs))


if __name__ == "__main__":
    import report

    project_dir = Path(sys.argv[1])
    try:
        run(project_dir, make_gemini(), lambda d, t: print(f"{d}/{t}", flush=True))
    except QuotaExhausted:
        sys.exit("Gemini kept refusing (rate limit), probably the daily quota. Finished work is saved; re-run later.")
    (project_dir / "report.html").write_text(report.build_html(project_dir))
    print(f"Wrote {project_dir / 'report.html'}")
