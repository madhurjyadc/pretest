"""Every model call lives here. Prompts are model-agnostic; backends only answer `ask`."""

import base64
import json
import re
import subprocess
import tempfile
import time

import anthropic
import numpy as np
from google import genai
from google.genai import errors, types

ACTIONS = {
    "buy": "buy this product",
    "sign up": "sign up for this",
    "click": "click on this",
    "say yes": "say yes to this",
}
USUALLY = {
    "buy": "buy this kind of product",
    "sign up": "sign up for this kind of service",
    "click": "click on this kind of thing",
    "say yes": "say yes to this kind of thing",
}
PRICES = {"claude-opus-5-6": (4.0, 20.0), "claude-haiku-5-5": (0.1, 0.5)}  # dollars for a million tokens in, out
RETRYABLE = {429, 500, 503}
MAX_ATTEMPTS = 6


class QuotaExhausted(Exception):
    """The backend's usage limit is used up. Waiting minutes will not help."""


def persona_text(p):
    return (
        f"You are {p['name']}, {p['age']} years old, {p['occupation']}. "
        f"Budget: {p['budget']}. {p['budget_note']} "
        f"Skepticism towards new products: {p['skepticism']}. {p['traits']}"
    )


def _system_prompt(persona):
    return (
        "You are taking part in a consumer research survey. Fully impersonate this person "
        "and answer exactly as they would, in their own voice.\n"
        f"{persona_text(persona)}\n"
        "Reply briefly to any questions posed to you."
    )


def direct_rating(ask, image, mime, persona, action):
    question = (
        f"How likely are you to {ACTIONS[action]}? Answer with a single number from "
        "1 (definitely not) to 5 (definitely yes). Reply with the number only."
    )
    raw = ask(_system_prompt(persona), question, image, mime)
    digit = re.search(r"[1-5]", raw)
    return raw, int(digit.group()) if digit else None


def reaction_question(action):
    """Benchmarked wording: see benchmark_grocery.py before changing it."""
    return (
        f"How likely are you to {ACTIONS[action]}? First judge whether people like you "
        f"usually {USUALLY[action]}, and whether the price, if shown, is a bargain, normal or "
        "expensive for it. Do not invent details about your life beyond what you were told.\n"
        "Start with one short sentence that says how likely you are to do it, in words only: "
        "no numbers, scores or odds. Be decisive if you are sure and say so if you are torn. "
        "Then give your honest reasons in 1-2 sentences."
    )


def reaction(ask, image, mime, persona, action, situation=""):
    setting = f"The situation: {situation}\n" if situation else ""
    return ask(_system_prompt(persona), setting + reaction_question(action), image, mime)


def reaction_as(ask, image, mime, persona, action, would, situation=""):
    """The reaction of someone whose decision is known: what won them over, or what stopped them."""
    setting = f"The situation: {situation}\n" if situation else ""
    return ask(
        _system_prompt(persona),
        f"{setting}You looked at this, weighed it up, and decided you {'would' if would else 'would not'} {ACTIONS[action]}.\n"
        "Start with one short sentence that says so in words only, in your own way: no numbers, scores or odds. "
        f"Then say in 1-2 sentences what {'won you over, and any doubt you still have' if would else 'stopped you'}. "
        "Do not invent details about your life beyond what you were told.",
        image,
        mime,
    )


def follow_up(ask, image, mime, persona, said, question):
    """The same simulated person answers one more question about what they just saw."""
    return ask(
        _system_prompt(persona),
        f"You looked at this and said: {said}\n\nThe interviewer now asks you: {question}\n"
        "Answer in 1 to 3 short, plain sentences, as yourself.",
        image,
        mime,
    )


def explain(ask, reactions, action):
    """What the reactions to one option have in common: {"pull": [], "push": [], "next": ""}."""
    listing = "\n".join(f"- {text}" for text in reactions)
    raw = ask(
        "You are a careful researcher who sums up interviews in plain, everyday words.",
        f"People looked at one option and said how likely they are to {ACTIONS[action]}:\n{listing}\n\n"
        "Return only JSON with three keys:\n"
        '"pull": up to 3 things that made people want it, most common first.\n'
        '"push": up to 3 things that put people off, most common first.\n'
        '"next": one specific change worth testing next, as an instruction of at most 18 words.\n'
        "Each pull and push is a phrase of 2 to 7 words. Use only what people said. Leave a list "
        "empty when nobody said such a thing.",
    )
    found = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip())
    return {
        "pull": [str(x) for x in found["pull"]][:3],
        "push": [str(x) for x in found["push"]][:3],
        "next": str(found["next"][0] if isinstance(found["next"], list) else found["next"]),
    }


def forecast_share(ask, image, mime, audience, action, facts="", past=()):
    """Share of real people (0 to 1) who would say yes to this page.

    Asks for the crowd's rate instead of counting panel votes: when everyone is 40% likely
    to buy, every persona says no and the votes add up to 0%, not 40%. Naming the normal
    price first matters: without it the forecast barely reacts to an expensive price.
    facts and past ([(what, share)], real results on other things) are only mentioned when
    there are any. Benchmarked wording: see benchmark_share.py before changing it.
    """
    known = f"What is really known about this group:\n{facts}\n\n" if facts else ""
    if past:
        known += (
            "Here is how many really said yes to other things:\n"
            + "\n".join(f"- {what} -> {100 * share:.0f}%" for what, share in past)
            + "\nFirst learn from these how this crowd behaves: which kinds of things it says yes to more or "
            "less than you would expect.\n\n"
        )
    raw = ask(
        "You forecast how real people behave in consumer surveys. You are judged on how "
        "close your percentages are to what actually happened.",
        f"A large, ordinary cross-section of this group took an online survey: {audience}. "
        f"Each person saw only this image and answered: would you {ACTIONS[action]}, yes or no?\n\n{known}"
        "Work it out in three short lines:\n"
        "1. What this kind of thing normally costs, and how far above or below that this "
        "price is (or say no price is shown).\n"
        "2. How many of this group want this kind of thing at all.\n"
        "3. How they react to this price. People say no quickly once a price is clearly "
        "above normal.\n"
        "Then end with a last line holding only the forecast percent who said yes, like 35%.",
        image,
        mime,
    )
    last_line = raw.strip().rsplit("\n", 1)[-1]
    found = re.fullmatch(r"\W*(\d+(?:\.\d+)?)\s*%?\W*", last_line)
    if not found or float(found.group(1)) > 100:
        raise ValueError(f"expected a percent from 0 to 100, got: {last_line[:200]}")
    return float(found.group(1)) / 100


def price_feelings(ask, image, mime, audience, besides):
    """What this crowd feels about a thing with a price: the numbers odds.felt() needs, or None without a price.

    Six feelings from 0 to 10, the percent who would buy, the normal and the fair price as a share of
    the price shown, and the percent who would buy at the normal price. besides are ordinary things
    with a price ("Whole milk, 1 gallon: $3.40"), because feelings are rated more evenly next to
    others. No real answers are shown. Benchmarked wording: see benchmark_feelings.py before changing it.
    """
    listing = "\n".join(f"{i}. {thing}" for i, thing in enumerate(["the thing in the image, at the price it shows", *besides], 1))
    raw = ask(
        "You forecast how real people behave in surveys. You are judged on how close your percentages are to what actually happened.",
        f"The crowd: {audience}. Each was shown one of these at a time in an online survey and asked: would you buy it, yes or no?\n\n{listing}\n\n"
        "If the image shows no price, reply with only: no price.\n\n"
        "Otherwise put yourself in this crowd's place, one thing at a time. Most of them are not fans of any one product. For each, rate from 0 to 10 "
        "how strongly the crowd as a whole feels:\n"
        "want: the pull of having it. need: it solves something they have to buy anyway. price pain: how much this price stings next to "
        "what it normally costs. doubt: not trusting it or not knowing it. guilt: feeling it is bad for them or wasteful. "
        "habit: they already buy this kind of thing.\n"
        "Then five numbers. yes: the percent who really said yes. price: the price shown. normal price: what this usually costs, in the same "
        "currency. fair price: the most a typical member of this crowd would call fair. buyers: the percent of the crowd who would say yes "
        "if it cost its normal price.\n"
        f"Reply with only {len(besides) + 1} lines, each like 7: 6, 4, 8, 2, 5, 3, 35, 6.00, 4.50, 5.00, 55 (number, colon, the eleven numbers in that order, no currency signs).",
        image,
        mime,
    )
    if "no price" in raw.lower():
        return None
    first = re.search(r"^\W*1\W*:(.+)$", raw, re.MULTILINE)
    found = [float(v) for v in re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3}\b)", "", first[1]))] if first else []
    if len(found) != 11 or max(found[:6]) > 10 or max(found[6], found[10]) > 100 or min(found[7:10]) <= 0:
        raise ValueError(f"expected eleven numbers, got: {raw[:200]}")
    *feelings, yes, shown, normal, fair, buyers = found
    return [*feelings, yes, normal / shown, fair / shown, buyers]


def same_kind(ask, image, mime, audience, action, kinds):
    """Which of kinds ({name: what was asked}) this page is an example of, or None.

    Real answers only help a forecast of the same kind of decision, so a doubtful match is None.
    """
    listing = "\n".join(f"{name}: {about}" for name, about in kinds.items())
    raw = ask(
        "You sort survey questions. You are strict: when in doubt, the answer is none.",
        f"This image will be shown to: {audience}. They will be asked: would you {ACTIONS[action]}?\n\n"
        f"We have real answers to these kinds of questions:\n{listing}\n\n"
        "Is this image an example of one of those kinds, with the same sort of thing on offer, the same sort of "
        "people and the same currency? A service, a subscription, an app, a restaurant or an advert without a "
        "product and price is not.\n"
        "Reply with only the name of the kind, or none.",
        image,
        mime,
    )
    said = raw.strip().strip(".").lower()
    return said if said in kinds else None


def lessons(ask, tests):
    """What several tests teach together: [{"point": str, "tests": [numbers from 1]}]."""
    listing = "\n\n".join(f"TEST {i}\n{text}" for i, text in enumerate(tests, 1))
    raw = ask(
        "You are a careful researcher who only claims what the evidence shows, in plain, everyday words.",
        f"These are tests of ideas for one product. Numbers are how many in 100 would say yes.\n\n{listing}\n\n"
        "What do they teach about these people that will still be true for the next idea? Return only a JSON "
        'list of up to 4 objects: {"point": one sentence of at most 16 words, "tests": the numbers of the '
        "tests that show it}. Only include a point that at least two tests show. A real result counts more "
        "than a forecast. Return [] if nothing repeats.",
    )
    found = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip())
    points = [{"point": str(x["point"]), "tests": sorted({int(n) for n in x["tests"] if 1 <= int(n) <= len(tests)})} for x in found]
    return [p for p in points if len(p["tests"]) > 1][:4]


def numbered_answers(raw, count):
    """The numbers in lines like "7: 3.5" or "7. 3.5". Empty unless there is one for each line, in order."""
    found = re.findall(r"^\W*(\d+)\W*?(?::\W*|[.)]\s+|\s[-–]\s)(\d+(?:\.\d+)?)", raw, re.MULTILINE)
    return [float(answer) for _, answer in found] if [int(n) for n, _ in found] == list(range(1, count + 1)) else []


def forecast_crowd(ask, crowd, question, options, past_results=()):
    """Share of the crowd (0 to 1) saying yes to each option, learned from real past results.

    options and past_results: [(name, [(condition, share)])], where condition is what changes,
    such as "at $3.99". Shares in options are ignored. Real results on other things teach the
    crowd's habits, such as saying yes to basics and no to treats.
    Benchmarked wording: see benchmark_crowd.py before changing it.
    """
    learn = ""
    if past_results:
        listing = "\n".join(
            f"- {name}: " + ", ".join(f"{condition} -> {100 * share:.0f}%" for condition, share in results)
            for name, results in past_results
        )
        learn = (
            f"Here is what real people said in this same survey about other things:\n{listing}\n\n"
            "First learn from these how this crowd behaves: which kinds of things it says yes to "
            "more or less than you would expect, and how the condition moves it. Then forecast the "
            "new ones.\n\n"
        )
    lines, count = [], 0
    for name, conditions in options:
        lines.append(name)
        for condition, _ in conditions:
            count += 1
            lines.append(f"  {count}. {condition}")
    raw = ask(
        "You forecast how real crowds behave in surveys. You are judged on how close your "
        "percentages are to what actually happened.",
        f"Large groups of {crowd} took an online survey. {question}\n\n{learn}NEW\n" + "\n".join(lines)
        + f"\n\nFor every numbered line, forecast the percent who said yes.\nReply with only {count} "
        "lines, each like 7: 35 (line number, colon, percent).",
    )
    shares = [percent / 100 for percent in numbered_answers(raw, count)]
    if not shares or not all(0 <= s <= 1 for s in shares):
        raise ValueError(f"expected {count} percents from 0 to 100, got: {raw[:200]}")
    return shares


def _as_asked(question, choices):
    return f"{question}\n   Answers: " + " | ".join(choices)


def forecast_answers(ask, crowd, questions, facts="", past=()):
    """Shares of a crowd (each adding up to 1) for each answer to each of questions, [(text, choices)].

    past is [(text, choices, shares)] of real answers. Benchmarked wording: see
    benchmark_contexts.py before changing it.
    """
    learn = f"What is really known about them:\n{facts}\n\n" if facts else ""
    if past:
        learn += (
            "Here is how this kind of crowd really answered other questions:\n\n"
            + "\n\n".join(
                f"- {_as_asked(text, choices)}\n   Really: " + " | ".join(f"{100 * p:.0f}%" for p in shares) for text, choices, shares in past
            )
            + "\n\nFirst learn from these how such a crowd spreads over the answers, where it bunches up and "
            "where it surprises you. Then forecast the new questions.\n\n"
        )
    listing = "\n\n".join(f"{i}. {_as_asked(text, choices)}" for i, (text, choices) in enumerate(questions, 1))
    raw = ask(
        "You forecast how real people answer surveys. You are judged on how close your percentages "
        "are to what actually happened.",
        f"The crowd: {crowd}.\n\n{learn}NEW QUESTIONS:\n\n{listing}\n\n"
        "For each, forecast what percent of the crowd picked each answer, in the order listed, adding up to 100.\n"
        f"Reply with only {len(questions)} lines, each like 7: 10, 25, 65 (question number, colon, percents).",
    )
    lines = dict(re.findall(r"^\W*(\d+)\W*:\s*(.+)$", raw, re.MULTILINE))
    found = []
    for i, (_, choices) in enumerate(questions, 1):
        values = [float(v) for v in re.findall(r"\d+(?:\.\d+)?", lines.get(str(i), ""))]
        if len(values) != len(choices) or not 90 < sum(values) < 110:
            raise ValueError(f"expected {len(choices)} percents for question {i}, got: {raw[:200]}")
        found.append([v / sum(values) for v in values])
    return found


def forecast_clicks(ask, headlines, past=(), crowd=None):
    """Clicks per 1,000 visitors for each headline, all from different stories.

    past is [[(clicks per 1,000, headline), (clicks per 1,000, headline)]], one pair for each real past
    test. Benchmarked wording: see benchmark_headlines.py before changing it.
    """
    learn = ""
    if past:
        blocks = ["\n".join(f"- {clicks:.0f} of 1,000 clicked: {headline}" for clicks, headline in pair) for pair in past]
        learn = (
            "Here are real past tests from this site. Each pair is one story shown under two headlines:\n\n"
            + "\n\n".join(blocks)
            + "\n\nFirst learn from these what this crowd clicks and what it scrolls past, especially where "
            "it surprises you. Then forecast the new headlines.\n\n"
        )
    listing = "\n".join(f"{i}. {h}" for i, h in enumerate(headlines, 1))
    raw = ask(
        "You forecast how real people behave online. You are judged on how close your forecasts are to what actually happened.",
        "Visitors to a US general-interest news and stories site (2013 to 2015) were each shown one "
        "headline for a story, always with the same picture, and either clicked it or scrolled past. "
        f"On average about 13 of every 1,000 visitors clicked.\n\n{learn}"
        + (f"The visitors who see the new headlines are: {crowd}.\n\n" if crowd else "")
        + f"NEW HEADLINES, each from a different story:\n{listing}\n\n"
        "For each, forecast how many of 1,000 visitors clicked.\n"
        f"Reply with only {len(headlines)} lines, each like 7: 13.5 (line number, colon, clicks per 1,000).",
    )
    found = re.findall(r"^\W*(\d+)\W*:\W*([\d.]+)", raw, re.MULTILINE)
    if [int(n) for n, _ in found] != list(range(1, len(headlines) + 1)):
        raise ValueError(f"expected {len(headlines)} forecasts, got: {raw[:200]}")
    return [float(clicks) for _, clicks in found]


def write_versions(ask, crowd, action, tried, reasons, count=4):
    """New versions of words that were tested. tried is [(words, result in words)], best first."""
    results = "\n".join(f"- {words}\n  ({how})" for words, how in tried)
    heard = "\n".join(f"- {r}" for r in reasons)
    raw = ask(
        "You are an excellent copywriter. You write plainly and specifically, you never use hype, and you never invent facts, numbers, "
        "offers or guarantees that you were not given.",
        f"The crowd: {crowd}.\nThe goal: more of them {ACTIONS[action]}.\n\nThese versions were tested, best first:\n{results}\n\n"
        + (f"What people said:\n{heard}\n\n" if heard else "")
        + f"Write {count} new versions that could beat the best one. Say the same true things about the same thing, at about the same length "
        "and in the same language. Make each one try a clearly different idea, and use what the results and the people tell you.\n"
        f"Return only a JSON list of {count} strings.",
    )
    found = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip())
    known = {words.strip().lower() for words, _ in tried}
    new = list(dict.fromkeys(" ".join(str(v).split()) for v in found if str(v).strip() and str(v).strip().lower() not in known))
    if not new:
        raise ValueError(f"expected {count} new versions, got: {raw[:200]}")
    return new[:count]


def answer_as(ask, crowd, people, question, choices, seats):
    """What ten simulated people say once the crowd's split is known, and why each answer gets picked.

    seats is how many of the people give each answer. Returns {"people": {id: {"answer": index, "said": str}},
    "why": [one sentence for each answer]}.
    """
    who = "\n".join(f"{i}. {p['name']}, {p['age']}, {p['occupation']}. {p['budget_note']} {p['traits']}" for i, p in enumerate(people, 1))
    answers = "\n".join(f"{i}. {choice}: {n} of them" for i, (choice, n) in enumerate(zip(choices, seats, strict=True), 1))
    raw = ask(
        "You write how ordinary people really talk: short, plain, specific, sometimes lukewarm. Never salesy.",
        f"These people are part of a crowd: {crowd}.\n{who}\n\nThey were asked: {question}\n\nThis is how they answered:\n{answers}\n\n"
        "Decide who gave which answer, keeping exactly those numbers and picking the person each answer fits best. "
        "Write what each says about their answer: one or two short sentences, first person. Then, for every answer, "
        "one sentence of at most 16 words on why people in this crowd pick it.\n"
        'Return only JSON: {"people": [{"person": 1, "answer": 2, "said": "..."}], "why": ["...", "..."]}',
    )
    found = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip())
    said = {
        people[int(x["person"]) - 1]["id"]: {"answer": int(x["answer"]) - 1, "said": str(x["said"])}
        for x in found["people"] if 1 <= int(x["person"]) <= len(people) and 1 <= int(x["answer"]) <= len(choices)
    }
    if len(said) != len(people) or len(found["why"]) != len(choices):
        raise ValueError(f"expected {len(people)} people and {len(choices)} reasons, got: {raw[:200]}")
    return {"people": said, "why": [str(w) for w in found["why"]]}


def rate_sentences(ask, sentences):
    """Score how likely each speaker is to act, 1.0 to 5.0. The rater sees only the sentences."""
    listing = "\n".join(f"{i}. {sentence}" for i, sentence in enumerate(sentences, 1))
    prompt = (
        "Each line is one person's statement about whether they will buy or sign up for "
        "something. Rate how likely that person is to do it: 1.0 definitely not, 2.0 probably "
        "not, 3.0 torn, 4.0 probably, 5.0 definitely. Use decimals for shades in between. "
        f"Judge only the words.\n\n{listing}\n\n"
        f"Reply with only {len(sentences)} lines, each like 7: 3.5 (line number, colon, rating)."
    )
    raw = ask("You are a careful survey coder.", prompt)
    ratings = numbered_answers(raw, len(sentences))
    if not ratings or not all(1 <= r <= 5 for r in ratings):
        raise ValueError(f"expected {len(sentences)} ratings from 1 to 5, got: {raw[:200]}")
    return ratings


def flesh_out_personas(ask, brief, skeletons, besides=()):
    """Fill in name, occupation, budget_note and traits. Age and budget come fixed.

    brief["facts"] is what the user really knows about the group; besides are people who are
    already in it, so that someone new is really someone else.

    The prompt never sees the product: people who know it arrive with ready-made opinions
    and repeat those instead of reacting to the page.
    """
    known = f"What is really known about this group:\n{brief['facts']}\n\n" if brief.get("facts") else ""
    others = "Already in the group, so write someone different: " + "; ".join(besides) + "\n\n" if besides else ""
    prompt = (
        f"The group: {brief['audience']}\n\n{known}{others}"
        "Write one realistic, distinct person from this group for each skeleton below. Every "
        "one of them must truly belong to the group as described, at any age or budget: if it "
        "names a job, a habit or a place, each person has it now. Vary everything else. Keep the "
        "given age, budget and skepticism exactly. Do not make them idealised fans. Return "
        "only a JSON list in the same order, each with: name, occupation (one short phrase), "
        "budget_note (one sentence on how they spend in general), traits (one sentence on "
        "daily life and how they decide what to buy). Facts about the person only: no "
        "opinions about any specific product, service, offer or brand.\n"
        f"{json.dumps(skeletons)}"
    )
    raw = ask("You write realistic consumer research personas.", prompt, temperature=1.0)
    people = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip())
    return [person | skeleton for skeleton, person in zip(skeletons, people, strict=True)]


class ClaudeCode:
    """Answers through the local `claude` CLI on the user's subscription.

    --safe-mode keeps CLAUDE.md, hooks and MCP servers out of the persona's prompt. An
    advisor model set in the user's settings gets through it, and personas then talk about it.
    The CLI has no temperature setting, so the paper's T=0.5 is not applied here.
    """

    def __init__(self, model):
        self.model = model

    def ask(self, system, prompt, image=None, mime=None, temperature=0.5):
        content = [{"type": "text", "text": prompt}]
        if image is not None:
            data = base64.b64encode(image).decode()
            source = {"type": "base64", "media_type": mime, "data": data}
            content.insert(0, {"type": "image", "source": source})
        message = {"type": "user", "message": {"role": "user", "content": content}}
        cmd = [
            "claude", "-p", "--safe-mode", "--model", self.model, "--tools", "",
            "--settings", '{"advisorModel": ""}',
            "--no-session-persistence", "--system-prompt", system,
            "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
        ]
        proc = subprocess.run(
            cmd, check=False, input=json.dumps(message) + "\n", capture_output=True, text=True,
            timeout=300, cwd=tempfile.gettempdir(),
        )
        results = [e for e in map(json.loads, proc.stdout.splitlines()) if e.get("type") == "result"]
        if not results:
            raise RuntimeError(f"claude CLI gave no result: {proc.stderr.strip()[:300]}")
        result = results[-1]
        if result.get("is_error"):
            text = str(result.get("result"))
            if "limit" in text.lower():
                raise QuotaExhausted(text)
            raise RuntimeError(f"claude CLI error: {text[:300]}")
        return (result.get("result") or "").strip()


class ClaudeAPI:
    """Answers through Claude's paid API, for when other people use Pretest too.

    check() runs before every call and may refuse it; note(dollars) hears what a call cost.
    """

    def __init__(self, model, effort, check, note):
        self.client = anthropic.Anthropic(max_retries=4, timeout=300)
        self.model, self.effort, self.check, self.note = model, effort, check, note

    def ask(self, system, prompt, image=None, mime=None, temperature=0.5):
        self.check()
        content = [{"type": "text", "text": prompt}]
        if image is not None:
            content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": mime, "data": base64.b64encode(image).decode()}})
        # When Opus declines something harmless, Anthropic tries another model of its choice. Haiku has no such model.
        spare = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"} if "opus" in self.model else {}
        try:
            answer = self.client.beta.messages.create(
                model=self.model, max_tokens=16_000, system=system, messages=[{"role": "user", "content": content}],
                output_config={"effort": self.effort}, **spare,
            )
        except anthropic.RateLimitError as e:
            raise QuotaExhausted("too many questions at once, try again in a minute") from e
        except anthropic.APIStatusError as e:
            if "credit balance" in str(e):
                raise QuotaExhausted("the Claude account has no credit left") from e
            raise RuntimeError(f"Claude answered with an error ({e.status_code})") from e
        except anthropic.APIConnectionError as e:
            raise RuntimeError("Claude could not be reached") from e
        fresh, out = PRICES[self.model]
        self.note((answer.usage.input_tokens * fresh + answer.usage.output_tokens * out) / 1e6)
        if answer.stop_reason == "refusal":
            raise RuntimeError("Claude declined to answer this one")
        return "".join(block.text for block in answer.content if block.type == "text").strip()


class Gemini:
    def __init__(self, model, embed_model, delay_s):
        self.client = genai.Client()
        self.model = model
        self.embed_model = embed_model
        self.delay_s = delay_s
        self._last_call = 0.0

    def _call(self, fn, **kwargs):
        for attempt in range(MAX_ATTEMPTS):
            wait = self.delay_s - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()
            try:
                return fn(**kwargs)
            except errors.APIError as e:
                if e.code == 429 and "PerDay" in str(e):
                    raise QuotaExhausted(str(e)) from e
                if e.code not in RETRYABLE or attempt == MAX_ATTEMPTS - 1:
                    raise
                hint = re.search(r"retry in ([\d.]+)s", str(e))
                pause = float(hint.group(1)) + 1 if hint else 5 * 2**attempt
                print(f"Gemini {e.code} on {kwargs['model']}, retrying in {pause:.0f}s", flush=True)
                time.sleep(pause)

    def ask(self, system, prompt, image=None, mime=None, temperature=0.5):
        contents = [types.Part.from_bytes(data=image, mime_type=mime), prompt] if image else prompt
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            top_p=0.9,
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        )
        response = self._call(
            self.client.models.generate_content, model=self.model, contents=contents, config=config
        )
        return (response.text or "").strip()

    def embed(self, texts):
        response = self._call(
            self.client.models.embed_content,
            model=self.embed_model,
            contents=texts,
            config=types.EmbedContentConfig(task_type="SEMANTIC_SIMILARITY"),
        )
        return np.array([e.values for e in response.embeddings])
