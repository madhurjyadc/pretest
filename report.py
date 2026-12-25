"""Read a project's saved answers for the app and the shareable report. Never calls the API."""

import base64
import io
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from PIL import Image

import library
import odds
import project as proj
from run_experiment import forecast_key, reaction_key, shown_share, why_key
from ssr import stance

# In 100 imagined launches, how many the leader has to win before we name it, and by how many points.
CLEAR, MIN_LEAD = 80, 5


def plain(text):
    """An answer as one paragraph, without the bold marks models like to add."""
    return " ".join(text.replace("**", "").split())


short = proj.one_line
FILTERS = {"short": short, "plain": plain}
TEMPLATES = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=True)
TEMPLATES.globals["static"] = "/static"  # the short address always works; files.py adds the fingerprint for pages of the app
TEMPLATES.filters |= FILTERS


def thumbnail_uri(path, width=900):
    img = Image.open(path).convert("RGB")
    img.thumbnail((width, width * 4))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def summarize(project_dir, crowd=None):
    """One row per option with whatever is known so far, highest forecast first.

    A crowd is one of library.crowds(project_dir); the first one when none is given.
    """
    crowd = crowd or next(iter(library.crowds(project_dir)), {})
    brief = proj.read_json(project_dir / "brief.json", {}) | crowd
    chats = proj.read_json(project_dir / "chats.json", {})
    results = proj.read_json(project_dir / "results.json", {})
    real = proj.read_json(project_dir / "real.json", {})
    said = proj.read_json(project_dir / "said.json", {})
    counts = proj.read_json(project_dir / "counts.json", {})
    rows = []
    for option, img in zip(proj.options(project_dir), proj.screenshots(project_dir), strict=True):
        keys = [(p, reaction_key(img, p, brief)) for p in crowd.get("people", [])]
        voices = [
            {
                "persona": p,
                "key": key,
                "text": plain(results[key]["ssr_text"]),
                "rating": results[key].get("rating"),
                "stance": stance(results[key].get("rating")),
                "chat": chats.get(key, []),
            }
            for p, key in keys if "ssr_text" in results.get(key, {})
        ]
        why = results.get(why_key(img, [results[v["key"]]["ssr_text"] for v in voices]))
        share = shown_share(results, img, brief) if crowd else None
        about = f"{crowd.get('id')}|{option['name']}"
        rows.append(option | {
            "in_100": None if share is None else round(100 * share),
            "likely": None if share is None else [round(100 * end) for end in odds.likely(share)],
            "felt": bool(crowd and results.get(forecast_key(img, brief), {}).get("felt")),
            "real": real.get(about),
            "said": said.get(about),
            "counts": counts.get(about),
            "voices": sorted(voices, key=lambda v: -(v["rating"] or 0)),
            "why": why,
            "done": share is not None and why is not None and bool(voices) and all(v["stance"] for v in voices),
        })
    return sorted(rows, key=lambda row: -1 if row["in_100"] is None else row["in_100"], reverse=True)


def _share(in_100):
    """Shown numbers are rounded, so a 0 only means less than half a person in 100."""
    return min(max(in_100, 0.5), 99.5) / 100


def verdict(rows, sure=CLEAR):
    """{"kind": "one" | "clear" | "close", "lead": points, "chance": wins in 100 launches}, or None without a forecast."""
    known = sorted((r["in_100"] for r in rows if r["in_100"] is not None), reverse=True)
    if not known:
        return None
    if len(known) == 1:
        return {"kind": "one", "lead": None, "chance": None}
    chance = min(99, round(100 * odds.chances([_share(n) for n in known])[0]))  # never promise 100
    lead = known[0] - known[1]
    return {"kind": "clear" if chance >= sure and lead >= MIN_LEAD else "close", "lead": lead, "chance": chance}


def real_check(rows):
    """Where a test stands once real visitors are counted, or None before anyone is.

    {"chances": {option: wins in 100}, "best": option, "more": people still needed for each version,
    0 when it is settled, None when they are too close to ever settle}
    """
    known = [r for r in rows if r["in_100"] is not None]
    if len(known) < 2 or not any(r["counts"] for r in known):
        return None
    found = odds.with_real_people([_share(r["in_100"]) for r in known], [r["counts"] or (0, 0) for r in known])
    best = max(zip(found["chances"], known, strict=True), key=lambda pair: pair[0])[1]
    more = found["more"]
    if more == 0 and any((r["counts"] or (0, 0))[1] < proj.ENOUGH for r in known):
        more = proj.ENOUGH - min((r["counts"] or (0, 0))[1] for r in known)
    return {
        "chances": {r["name"]: min(99, round(100 * c)) for r, c in zip(known, found["chances"], strict=True)},
        "best": best["name"], "more": more,
    }


def digest(slug):
    """A finished test in plain words, for finding what several tests teach together. None if unfinished."""
    path = proj.PROJECTS_DIR / slug
    brief = proj.read_json(path / "brief.json", {})
    lines = [f"{brief['name']} (would they {brief['action']}?)"]
    for crowd in library.crowds(path):
        rows = summarize(path, crowd)
        if not rows or not all(r["done"] for r in rows):
            return None
        lines.append(f"Asked: {crowd['audience']}")
        for r in rows:
            real = f", REAL RESULT {r['real']:g}" if r["real"] is not None else ""
            why = f". Drawn in by: {', '.join(r['why']['pull']) or 'nothing'}. Put off by: {', '.join(r['why']['push']) or 'nothing'}"
            lines.append(f"- {short(r['label'], 140)}: {r['in_100']}{real}{why}")
    return "\n".join(lines) if len(lines) > 1 else None


def track_record(slugs=None):
    """Tests where someone wrote down what really happened, newest first. All tests, or just these."""
    tests, waiting = [], []
    for slug in proj.list_projects() if slugs is None else slugs:
        path = proj.PROJECTS_DIR / slug
        brief, heard = proj.read_json(path / "brief.json", {}), False
        crowds = library.crowds(path)
        for crowd in crowds:
            known = [r for r in summarize(path, crowd) if r["in_100"] is not None]
            # Judge the forecast that was made before the result was in.
            rows = [r | {"in_100": r["said"] if r["said"] is not None else r["in_100"]} for r in known if r["real"] is not None]
            if not rows:
                continue
            heard = True
            rows.sort(key=lambda r: -r["in_100"])
            tests.append({
                "slug": slug,
                "name": brief["name"] + (f", {crowd['name']}" if len(crowds) > 1 else ""),
                "rows": rows,
                "saved": (path / "real.json").stat().st_mtime,
                # A close call names no winner, so it can be neither right nor wrong.
                "picked": rows[0] is max(rows, key=lambda r: r["real"]) if verdict(rows)["kind"] == "clear" else None,
            })
        if not heard and any(r["in_100"] is not None for c in crowds for r in summarize(path, c)):
            waiting.append({"slug": slug, "name": brief["name"]})
    misses = [abs(r["in_100"] - r["real"]) for t in tests for r in t["rows"]]
    compared = [t["picked"] for t in tests if t["picked"] is not None]
    return {
        "tests": sorted(tests, key=lambda t: -t["saved"]),
        "waiting": waiting,
        "miss": round(sum(misses) / len(misses)) if misses else None,
        "options": len(misses),
        "right": sum(compared),
        "compared": len(compared),
    }


def sections(project_dir, picture):
    """What the shareable report shows: one section per audience. picture(name) gives an image address."""
    found, sure = [], library.sure(proj.read_json(project_dir / "brief.json", {}).get("project", ""))
    for crowd in library.crowds(project_dir):
        rows = [row | {"src": picture(row["name"])} for row in summarize(project_dir, crowd)]
        found.append({"crowd": crowd, "rows": rows, "verdict": verdict(rows, sure)})
    return found


def build_html(project_dir, nonce=""):
    brief = proj.read_json(project_dir / "brief.json", {})
    parts = sections(project_dir, lambda name: thumbnail_uri(project_dir / "samples" / name))
    return TEMPLATES.get_template("report.html").render(brief=brief, sections=parts, nonce=nonce)


if __name__ == "__main__":
    project_dir = Path(sys.argv[1])
    (project_dir / "report.html").write_text(build_html(project_dir))
    print(f"Wrote {project_dir / 'report.html'}")
