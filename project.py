"""A test is a folder: brief.json, crowds.json, samples/, results.json, real.json, chats.json.

The folders sit in projects/, which is older than the projects people make in the app; those and
the audiences belong to library.py. samples/ holds one picture per option. An option typed as
words is drawn as a picture too, so every option goes through the same forecast; options.json
remembers its words and labels.json the names given to pictures. removed/ keeps deleted options,
so a removal can be undone. crowds.json is written by library.py.

This module owns that layout so the app, the experiment and the report agree on it.
"""

import hashlib
import io
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PROJECTS_DIR = Path(os.environ.get("PRETEST_DATA") or Path(__file__).parent / "projects")
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
MAX_OPTIONS = 6
ENOUGH = 50  # real visitors before a result counts
CARD_FONTS = [
    f"/System/Library/Fonts/{name}"
    for name in ("HelveticaNeue.ttc", "Kohinoor.ttc", "KohinoorBangla.ttc", "Supplemental/Arial Unicode.ttf")
] + [f"/usr/share/fonts/truetype/noto/NotoSans{script}-Regular.ttf" for script in ("", "Devanagari", "Bengali")]  # on a Linux server
BUDGETS = ["tight", "moderate", "comfortable"]
SKEPTICISM = ["low", "medium", "high"]


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "project"


def one_line(text, length=60):
    text = " ".join(text.split())
    return text if len(text) <= length else (text[: length - 1].rsplit(" ", 1)[0]).rstrip(" ,;:.") + "…"


def short_name(text, length=34):
    """The first few words, never cut in the middle of one."""
    words, name = text.rstrip(" .").split(), ""
    for word in words:
        if name and len(name) + len(word) >= length:
            break
        name = f"{name} {word}".strip()
    return one_line(name.rstrip(",;"), length + 10)


def write_json(path, data):
    """Write to a temp file, then rename: a crash never leaves half-written JSON. Each writer has a file of its own."""
    tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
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


def create(name, brief):
    """A new folder. A name that is taken gets a number, so no test overwrites another."""
    base = slug = slugify(name)[:60].strip("-")
    number = 1
    while (PROJECTS_DIR / slug).exists():
        number += 1
        slug = f"{base}-{number}"
    path = PROJECTS_DIR / slug
    (path / "samples").mkdir(parents=True)
    write_json(path / "brief.json", brief)
    return path


def duplicate(project_dir, name):
    """The same test under a new name. Answers come along, because they belong to the very same options and
    people. What real visitors did stays with the test they saw."""
    path = create(name, read_json(project_dir / "brief.json", {}) | {"name": name})
    for picture in screenshots(project_dir):
        shutil.copy2(picture, path / "samples" / picture.name)
    for filename in ("options.json", "labels.json", "crowds.json", "results.json"):
        if (project_dir / filename).exists():
            shutil.copy2(project_dir / filename, path / filename)
    return path


def trash(project_dir):
    """Out of the list, but still on disk in projects/.trash."""
    bin_ = PROJECTS_DIR / ".trash"
    bin_.mkdir(exist_ok=True)
    project_dir.rename(bin_ / f"{project_dir.name}-{int(time.time())}")


def _can_draw(font, char):
    missing = font.getmask("\U0010fffe")
    mask = font.getmask(char)
    return char.isspace() or (mask.size, bytes(mask)) != (missing.size, bytes(missing))


def word_card(words):
    """The words on a plain white card, as PNG bytes.

    Picks the font that knows the most of these characters. One that no font knows, such as an
    emoji, is left out: an empty box would confuse whoever reads the card.
    """
    fonts = [ImageFont.truetype(path, 40) for path in CARD_FONTS if Path(path).exists()] or [ImageFont.load_default(40)]
    chars = set(words)
    font = max(fonts, key=lambda f: sum(_can_draw(f, c) for c in chars))
    words = "".join(c for c in words if _can_draw(font, c))
    lines = []
    for paragraph in words.splitlines():
        line = ""
        for word in paragraph.split():
            if line and font.getlength(f"{line} {word}") > 820:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        lines.append(line)
    card = Image.new("RGB", (900, 120 + 56 * len(lines)), "white")
    ImageDraw.Draw(card).multiline_text((40, 50), "\n".join(lines), "black", font, spacing=12)
    out = io.BytesIO()
    card.save(out, "PNG")
    return out.getvalue()


def _next_name(project_dir, stem, suffix):
    numbers = [int(m.group(1)) for folder in ("samples", "removed")
               for p in (project_dir / folder).glob("*") if (m := re.match(r"(\d\d)-", p.name))]
    return f"{max(numbers, default=0) + 1:02d}-{slugify(stem)[:40].strip('-')}{suffix}"


def _remember(project_dir, filename, **values):
    write_json(project_dir / filename, read_json(project_dir / filename, {}) | values)


def set_words(project_dir, name, words):
    """New words are a new thing to judge, so real results for the old words are dropped."""
    (project_dir / "samples" / name).write_bytes(word_card(words))
    _remember(project_dir, "options.json", **{name: words})
    for filename in ("real.json", "counts.json", "said.json"):
        if known := read_json(project_dir / filename, {}):
            write_json(project_dir / filename, {k: v for k, v in known.items() if not k.endswith(f"|{name}")})


def set_label(project_dir, name, label):
    _remember(project_dir, "labels.json", **{name: label})


def set_real(project_dir, name, audience_id, yes, saw, said):
    """How many real people saw an option and said yes, next to what the forecast said that day. saw 0 forgets it.

    The forecast is kept too because later runs learn from real results, and a track record has
    to judge the forecast that was made before anyone knew. The first few visitors say too little
    to learn from or to judge by, so the real share, 0 to 100, only exists after ENOUGH of them.
    """
    key = f"{audience_id}|{name}"
    share = round(100 * yes / saw, 1) if saw >= ENOUGH else None
    for filename, number in (("counts.json", [yes, saw] if saw else None), ("real.json", share), ("said.json", said if saw else None)):
        known = read_json(project_dir / filename, {}) | {key: number}
        write_json(project_dir / filename, {k: v for k, v in known.items() if v is not None})


def add_words(project_dir, words):
    name = _next_name(project_dir, words, ".png")
    set_words(project_dir, name, words)
    return name


def remove_option(project_dir, name):
    (project_dir / "removed").mkdir(exist_ok=True)
    (project_dir / "samples" / name).replace(project_dir / "removed" / name)


def restore_option(project_dir, name):
    (project_dir / "removed" / name).replace(project_dir / "samples" / name)


def add_chat(project_dir, key, question, answer):
    """One more question to one person about one option. key is that answer's key in results.json."""
    chats = read_json(project_dir / "chats.json", {})
    chats.setdefault(key, []).append({"question": question, "answer": answer})
    write_json(project_dir / "chats.json", chats)


def add_picture(project_dir, filename, data):
    """Raises ValueError when the file is not a picture we can show."""
    suffix = Path(filename).suffix.lower()
    try:
        Image.open(io.BytesIO(data)).verify()
    except Exception as e:
        raise ValueError("That file isn't a picture we can read. Try a PNG or JPG.") from e
    if suffix not in IMAGE_TYPES:
        raise ValueError("Pictures need to be PNG, JPG or WebP.")
    name = _next_name(project_dir, Path(filename).stem, suffix)
    (project_dir / "samples" / name).write_bytes(data)
    return name


def options(project_dir):
    """[{name, words, label}] in the order they were added. words is None for a picture."""
    words = read_json(project_dir / "options.json", {})
    labels = read_json(project_dir / "labels.json", {})
    result = []
    for i, path in enumerate(screenshots(project_dir)):
        stem = re.sub(r"^(\d\d|[a-z])-", "", path.stem)
        named = not re.search(r"\d{4}|^(paste|image|img|screenshot)\b", stem, re.IGNORECASE)
        picture = stem.replace("-", " ").replace("_", " ").capitalize() if named else f"Picture {i + 1}"
        result.append({"name": path.name, "words": words.get(path.name), "label": words.get(path.name) or labels.get(path.name) or picture})
    return result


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
