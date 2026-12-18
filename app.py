"""Pretest web UI. Run: .venv/bin/python app.py, then open http://127.0.0.1:5050"""

import json
import threading

from flask import (
    Flask,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
)
from werkzeug.utils import secure_filename

import project as proj
import report
import run_experiment as exp
from llm import ACTIONS, QuotaExhausted

app = Flask(__name__)
PERSONA_KEYS = {"id", "name", "age", "occupation", "budget", "budget_note", "skepticism", "traits"}
runs = {}
backends = None


def get_backends():
    global backends
    backends = backends or exp.make_backends()
    return backends


def project_dir(slug):
    path = proj.PROJECTS_DIR / secure_filename(slug)
    if not (path / "brief.json").exists():
        abort(404)
    return path


def brief_from_form():
    form = request.form
    age_min, age_max = sorted([int(form["age_min"]), int(form["age_max"])])
    if form["action"] not in ACTIONS:
        abort(400)
    return {
        "name": form["name"].strip(),
        "description": form["description"].strip(),
        "audience": form["audience"].strip(),
        "age_min": age_min,
        "age_max": age_max,
        "action": form["action"],
    }


def project_images(path, rows):
    """Image tiles in rank order: scored best first, then unscored by name."""
    scored = {r["name"]: r for r in rows}
    names = [s.name for s in proj.screenshots(path)]
    names.sort(key=lambda n: (n not in scored, -scored[n]["ssr_mean"] if n in scored else 0, n))
    slug = path.name
    return [{"name": n, "url": f"/p/{slug}/img/{n}", "result": scored.get(n)} for n in names]


def render_project(slug, error=None):
    path = project_dir(slug)
    personas = proj.read_json(path / "personas.json", [])
    rows = report.summarize(path)
    status = {"state": "idle", "done": 0, "total": 0, "error": None, **runs.get(slug, {})}
    images = project_images(path, rows)
    return render_template(
        "project.html",
        slug=slug,
        brief=proj.read_json(path / "brief.json", {}),
        actions=ACTIONS,
        personas=personas,
        personas_json=json.dumps(personas, indent=2),
        images=images,
        rows=rows,
        status=status,
        running=status["state"] == "running",
        error=error,
    )


def project_card(slug):
    path = proj.PROJECTS_DIR / slug
    rows = report.summarize(path)
    return {
        "slug": slug,
        "brief": proj.read_json(path / "brief.json", {}),
        "images": len(proj.screenshots(path)),
        "people": len(proj.read_json(path / "personas.json", [])),
        "best": rows[0]["ssr_mean"] if rows else None,
    }


@app.get("/")
def index():
    return render_template("index.html", projects=[project_card(s) for s in proj.list_projects()])


@app.get("/new")
def new_form():
    return render_template("new.html", brief=None, actions=ACTIONS)


@app.post("/new")
def new_project():
    brief = brief_from_form()
    slug = proj.slugify(brief["name"])
    path = proj.PROJECTS_DIR / slug
    (path / "samples").mkdir(parents=True, exist_ok=True)
    proj.write_json(path / "brief.json", brief)
    return redirect(f"/p/{slug}")


@app.get("/p/<slug>")
def show_project(slug):
    return render_project(slug)


@app.post("/p/<slug>/brief")
def save_brief(slug):
    proj.write_json(project_dir(slug) / "brief.json", brief_from_form())
    return redirect(f"/p/{slug}")


@app.post("/p/<slug>/personas/generate")
def generate_personas(slug):
    try:
        exp.make_personas(project_dir(slug), get_backends()[0])
    except Exception as e:  # noqa: BLE001 - shown to the user in the UI
        return render_project(slug, f"Persona generation failed: {e}")
    return redirect(f"/p/{slug}")


@app.post("/p/<slug>/personas")
def save_personas(slug):
    try:
        personas = json.loads(request.form["personas"])
        bad = [p for p in personas if not PERSONA_KEYS <= set(p)]
        if not isinstance(personas, list) or bad:
            raise ValueError(f"every persona needs: {', '.join(sorted(PERSONA_KEYS))}")
    except (ValueError, TypeError) as e:
        return render_project(slug, f"Personas not saved: {e}")
    proj.write_json(project_dir(slug) / "personas.json", personas)
    return redirect(f"/p/{slug}")


@app.post("/p/<slug>/upload")
def upload(slug):
    samples = project_dir(slug) / "samples"
    for f in request.files.getlist("files"):
        name = secure_filename(f.filename or "")
        if name and "." + name.rsplit(".", 1)[-1].lower() in proj.IMAGE_TYPES:
            f.save(samples / name)
    return redirect(f"/p/{slug}")


@app.post("/p/<slug>/delete/<name>")
def delete_screenshot(slug, name):
    (project_dir(slug) / "samples" / secure_filename(name)).unlink(missing_ok=True)
    return redirect(f"/p/{slug}")


@app.get("/p/<slug>/img/<name>")
def screenshot(slug, name):
    return send_from_directory(project_dir(slug) / "samples", name)


@app.post("/p/<slug>/run")
def start_run(slug):
    path = project_dir(slug)
    if runs.get(slug, {}).get("state") != "running":
        runs[slug] = {"state": "running", "done": 0, "total": 0}
        threading.Thread(target=run_in_background, args=(slug, path), daemon=True).start()
    return redirect(f"/p/{slug}")


def run_in_background(slug, path):
    status = runs[slug]

    def on_progress(done, total):
        status.update(done=done, total=total)

    try:
        exp.run(path, *get_backends(), on_progress)
        (path / "report.html").write_text(report.build_html(path))
        status["state"] = "done"
    except QuotaExhausted:
        status.update(state="error", error="Daily free-tier quota for this model is used up (it resets at midnight Pacific). Finished answers are saved; run again then to continue.")
    except Exception as e:  # noqa: BLE001 - shown to the user in the UI
        status.update(state="error", error=f"Run stopped: {e}. Finished answers are saved; run again to continue.")


@app.get("/p/<slug>/status")
def run_status(slug):
    return jsonify(runs.get(slug, {"state": "idle"}))


@app.get("/p/<slug>/report")
def show_report(slug):
    return report.build_html(project_dir(slug))


if __name__ == "__main__":
    app.run(port=5050, debug=False)
