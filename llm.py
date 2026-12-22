"""Every model call lives here. Prompts are model-agnostic; backends only answer `ask`."""

import base64
import json
import re
import subprocess
import tempfile
import time

import numpy as np
from google import genai
from google.genai import errors, types

ACTIONS = {"buy": "buy this product", "sign up": "sign up for this"}
USUALLY = {"buy": "buy this kind of product", "sign up": "sign up for this kind of service"}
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


def reaction(ask, image, mime, persona, action):
    return ask(_system_prompt(persona), reaction_question(action), image, mime)


def flesh_out_personas(ask, brief, skeletons):
    """Fill in name, occupation, budget_note and traits. Age and budget come fixed.

    The prompt never sees the product: people who know it arrive with ready-made opinions
    and repeat those instead of reacting to the page.
    """
    prompt = (
        f"Target audience: {brief['audience']}\n\n"
        "Write one realistic, distinct person for each skeleton below. Keep the given "
        "age, budget and skepticism exactly. Make them varied, not idealised fans. Return "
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

    --safe-mode keeps CLAUDE.md, hooks and MCP servers out of the persona's prompt.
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
