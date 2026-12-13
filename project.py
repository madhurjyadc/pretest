"""A project is a folder: brief.json, personas.json, samples/, results.json.

This module owns that layout so the app, the experiment and the report agree on it.
"""

import hashlib
import json
import os
import re
from pathlib import Path

PROJECTS_DIR = Path(__file__).parent / "projects"
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
BUDGETS = ["tight", "moderate", "comfortable"]
SKEPTICISM = ["low", "medium", "high"]


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "project"


def write_json(path, data):
    """Write to a temp file, then rename: a crash never leaves half-written JSON."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, path)


def read_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def list_projects():
    if not PROJECTS_DIR.exists():
        return []
    return sorted(p.name for p in PROJECTS_DIR.iterdir() if (p / "brief.json").exists())


def screenshots(project_dir):
    samples = project_dir / "samples"
    if not samples.exists():
        return []
    return sorted(p for p in samples.iterdir() if p.suffix.lower() in IMAGE_TYPES)


def short_hash(data):
    return hashlib.sha1(data).hexdigest()[:10]


def record_key(image_path, persona, model_id):
    """Changes when the screenshot's pixels, the persona's details or the model change."""
    persona_bytes = json.dumps(persona, sort_keys=True).encode()
    return f"{model_id}|{short_hash(image_path.read_bytes())}|{short_hash(persona_bytes)}"


def persona_skeletons(age_min, age_max, n=10):
    """Spread age, budget and skepticism evenly so the panel can't cluster.

    Budget and skepticism cycle at different rates, so all 9 combinations appear.
    """
    step = (age_max - age_min) / max(n - 1, 1)
    return [
        {
            "id": f"p{i + 1}",
            "age": round(age_min + i * step),
            "budget": BUDGETS[(2 * i) % 3],
            "skepticism": SKEPTICISM[(i + i // 3) % 3],
        }
        for i in range(n)
    ]
