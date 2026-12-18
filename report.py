"""Turn a project's results.json into report.html. No API calls, so it is free to re-run."""

import base64
import io
import sys
from pathlib import Path

import numpy as np
from jinja2 import Environment, FileSystemLoader
from PIL import Image

import project as proj
from run_experiment import MODEL_ID
from ssr import ks_similarity

TEMPLATES = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"))


def thumbnail_uri(path, width=900):
    img = Image.open(path).convert("RGB")
    img.thumbnail((width, width * 4))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def summarize(project_dir):
    """One row per screenshot that has results, best SSR mean first."""
    personas = proj.read_json(project_dir / "personas.json", [])
    results = proj.read_json(project_dir / "results.json", {})
    rows = []
    for img in proj.screenshots(project_dir):
        pairs = [(p, results.get(proj.record_key(img, p, MODEL_ID))) for p in personas]
        pairs = [(p, r) for p, r in pairs if r and r.get("ssr_pmf")]
        if not pairs:
            continue
        means = np.array([r["ssr_mean"] for _, r in pairs])
        ssr_pmf = np.mean([r["ssr_pmf"] for _, r in pairs], axis=0)
        ratings = [r["dlr_rating"] for _, r in pairs if r.get("dlr_rating")]
        dlr_pmf = np.bincount(ratings, minlength=6)[1:] / max(len(ratings), 1)
        rows.append({
            "name": img.name,
            "n": len(pairs),
            "ssr_mean": float(means.mean()),
            "ssr_se": float(means.std(ddof=1) / np.sqrt(len(means))) if len(means) > 1 else 0.0,
            "dlr_mean": float(np.mean(ratings)) if ratings else None,
            "ssr_pmf": ssr_pmf.round(3).tolist(),
            "dlr_pmf": dlr_pmf.round(3).tolist(),
            "agreement": ks_similarity(dlr_pmf, ssr_pmf) if ratings else None,
            "quotes": sorted(
                ({"persona": p, "text": r["ssr_text"], "ssr": r["ssr_mean"],
                  "dlr": r.get("dlr_rating")} for p, r in pairs),
                key=lambda q: q["ssr"],
            ),
        })
    return sorted(rows, key=lambda row: -row["ssr_mean"])


def build_html(project_dir):
    brief = proj.read_json(project_dir / "brief.json", {})
    rows = summarize(project_dir)
    for row in rows:
        row["src"] = thumbnail_uri(project_dir / "samples" / row["name"])
    return TEMPLATES.get_template("report.html").render(brief=brief, rows=rows)


if __name__ == "__main__":
    project_dir = Path(sys.argv[1])
    (project_dir / "report.html").write_text(build_html(project_dir))
    print(f"Wrote {project_dir / 'report.html'}")
