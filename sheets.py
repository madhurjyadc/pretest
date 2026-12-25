"""Spreadsheets in and out: results as CSV, and real numbers from an analytics export. No files, no API."""

import csv
import io
import re

NAME = ("version", "variant", "variation", "option", "headline", "experience", "label", "name", "page", "title", "price", "ad", "subject")
SAW = ("visitors", "users", "sessions", "impressions", "views", "saw", "participants", "recipients", "delivered", "reach", "people", "sent")
YES = ("conversions", "converted", "clicks", "signups", "sign ups", "purchases", "orders", "key events", "yes", "buyers", "goals", "opens", "leads")
MOST_ROWS = 5000


def safe(cell):
    """A spreadsheet runs a cell that starts with = + - or @ as a formula, so words like that get a quote in front."""
    text = "" if cell is None else str(cell)
    return f"'{text}" if isinstance(cell, str) and text.lstrip()[:1] in tuple("=+-@") else text


def write(rows):
    """Rows of cells as the bytes of a CSV file that Excel, Numbers and Google Sheets all open well."""
    out = io.StringIO()
    csv.writer(out).writerows([[safe(cell) for cell in row] for row in rows])
    return out.getvalue().encode("utf-8-sig")


def _number(cell):
    """1,234 and 12.5% as numbers, or None."""
    text = re.sub(r"[\s,]", "", cell)
    found = re.fullmatch(r"(\d+(?:\.\d+)?)(%?)", text)
    return float(found[1]) / (100 if found[2] else 1) if found else None


def _column(heads, words, taken=()):
    """The column whose name is one of words, or else the first that contains one."""
    free = [(i, h) for i, h in enumerate(heads) if i not in taken]
    for fits in (lambda h, w: h == w, lambda h, w: re.search(rf"\b{re.escape(w)}\b", h)):
        for word in words:
            for i, head in free:
                if fits(head, word) and not re.search(r"\b(rate|per|%|cost|value)\b", head):
                    return i
    return None


def read_results(data):
    """[{"label", "saw", "yes"}] from a CSV or tab-separated export, rows about the same version added up.

    Raises ValueError with words for the person who sent it.
    """
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "latin-1", "replace")
    if "\0" in text or text.startswith("PK"):
        raise ValueError("That isn’t a CSV file. In your spreadsheet, choose Download or Export, then CSV.")
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]  # Google Analytics starts with # notes
    if len(lines) < 2:
        raise ValueError("The file needs a row of column names and at least one row of numbers.")
    split = max(",;\t", key=lambda sign: lines[0].count(sign))
    rows = list(csv.reader(lines[: MOST_ROWS + 1], delimiter=split))
    heads = [re.sub(r"[_\s]+", " ", h).strip().lower() for h in rows[0]]
    saw = _column(heads, SAW)
    yes = _column(heads, YES, (saw,))
    name = _column(heads, NAME, (saw, yes))
    missing = [what for what, at in (("the version", name), ("how many people saw it", saw), ("how many said yes", yes)) if at is None]
    if missing:
        raise ValueError(f"No column for {' or '.join(missing)}. Name the columns Version, Visitors and Conversions.")
    found = {}
    for row in rows[1:]:
        if len(row) <= max(name, saw, yes) or not row[name].strip():
            continue
        seen, said = _number(row[saw]), _number(row[yes])
        if seen is None or said is None:
            continue
        total = found.setdefault(row[name].strip(), [0, 0])
        total[0] += round(seen)
        total[1] += round(said)
    if not found:
        raise ValueError("No numbers found under those columns.")
    return [{"label": label, "saw": s, "yes": y} for label, (s, y) in found.items()]


def _plain(text):
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def match(found, options):
    """Which rows belong to which options: ({option name: row}, [labels nobody recognised]).

    options is [(name, label)]. A row counts only when its words are the option's, or its letter (A, B, Variant C).
    """
    matched, lost = {}, []
    for row in found:
        words = _plain(row["label"])
        letter = re.fullmatch(r"(?:(?:variant|variation|version|option) )?([a-f])", words)
        hits = [n for n, label in options if _plain(label) == words] or [n for n, label in options if len(words) > 7 and _plain(label).startswith(words)]
        if not hits and letter and ord(letter[1]) - 97 < len(options):
            hits = [options[ord(letter[1]) - 97][0]]
        if len(hits) == 1 and hits[0] not in matched:
            matched[hits[0]] = row
        else:
            lost.append(row["label"])
    return matched, lost
