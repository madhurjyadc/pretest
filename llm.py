"""Every Gemini API call lives here: pacing, retries, and the prompts."""

import json
import re
import time

import numpy as np
from google import genai
from google.genai import errors, types

ACTIONS = {"buy": "buy this product", "sign up": "sign up for this"}
RETRYABLE = {429, 500, 503}
MAX_ATTEMPTS = 6


class QuotaExhausted(Exception):
    """Still rate-limited after every retry: most likely the daily free-tier quota."""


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


class Gemini:
    def __init__(self, vision_model, embed_model, delay_s):
        self.client = genai.Client()
        self.vision_model = vision_model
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
                if e.code not in RETRYABLE:
                    raise
                if attempt == MAX_ATTEMPTS - 1:
                    if e.code == 429:
                        raise QuotaExhausted(str(e)) from e
                    raise
                hint = re.search(r"retry in ([\d.]+)s", str(e))
                pause = float(hint.group(1)) + 1 if hint else 5 * 2**attempt
                print(f"Gemini {e.code} on {kwargs['model']}, retrying in {pause:.0f}s", flush=True)
                time.sleep(pause)

    def _ask(self, system, contents, temperature=0.5, json_out=False):
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            top_p=0.9,
            thinking_config=types.ThinkingConfig(thinking_budget=0),
            response_mime_type="application/json" if json_out else None,
        )
        response = self._call(
            self.client.models.generate_content,
            model=self.vision_model,
            contents=contents,
            config=config,
        )
        return (response.text or "").strip()

    def _image_prompt(self, image, mime, question):
        return [types.Part.from_bytes(data=image, mime_type=mime), question]

    def direct_rating(self, image, mime, persona, action):
        question = (
            f"How likely are you to {ACTIONS[action]}? Answer with a single number from "
            "1 (definitely not) to 5 (definitely yes). Reply with the number only."
        )
        raw = self._ask(_system_prompt(persona), self._image_prompt(image, mime, question))
        digit = re.search(r"[1-5]", raw)
        return raw, int(digit.group()) if digit else None

    def reaction(self, image, mime, persona, action):
        question = (
            f"How likely are you to {ACTIONS[action]}? Give your honest reaction in 2-3 "
            "sentences: what draws you in or puts you off."
        )
        return self._ask(_system_prompt(persona), self._image_prompt(image, mime, question))

    def embed(self, texts):
        response = self._call(
            self.client.models.embed_content,
            model=self.embed_model,
            contents=texts,
            config=types.EmbedContentConfig(task_type="SEMANTIC_SIMILARITY"),
        )
        return np.array([e.values for e in response.embeddings])

    def flesh_out_personas(self, brief, skeletons):
        """Fill in name, occupation, budget_note and traits. Age and budget come fixed."""
        prompt = (
            f"Product: {brief['name']}. {brief['description']}\n"
            f"Target audience: {brief['audience']}\n\n"
            "Write one realistic, distinct person for each skeleton below. Keep the given "
            "age, budget and skepticism exactly. Make them varied, not idealised fans. Return a "
            "JSON list in the same order, each with: name, occupation (one short phrase), "
            "budget_note (one sentence on how they spend), traits (one sentence on attitude "
            "and what makes them skeptical).\n"
            f"{json.dumps(skeletons)}"
        )
        people = json.loads(self._ask(None, prompt, temperature=1.0, json_out=True))
        return [person | skeleton for skeleton, person in zip(skeletons, people, strict=True)]
