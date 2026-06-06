"""
core/llm_client.py
All communication with the Groq API lives here and nowhere else.

Two public functions:
  parse_pdf_text(raw_text)          → dict of {parameter: value}
  synthesize_findings(patient, findings) → structured plain-English string
"""

import json
import os

import requests
from dotenv import load_dotenv

from config.prompts import PARSER_SYSTEM_PROMPT, SYNTHESIZER_SYSTEM_PROMPT

load_dotenv()

_GROQ_API_KEY = os.getenv("GROQ_API_KEY")
_GROQ_URL     = "https://api.groq.com/openai/v1/chat/completions"
_MODEL        = "llama-3.3-70b-versatile"
_HEADERS      = {
    "Authorization": f"Bearer {_GROQ_API_KEY}",
    "Content-Type":  "application/json",
}


def _chat(system: str, user: str, temperature: float = 0.1) -> str:
    """
    Single Groq chat completion call.
    Raises RuntimeError on HTTP failure so callers can surface a clean error.
    """
    payload = {
        "model":       _MODEL,
        "temperature": temperature,
        "messages": [
            {"role": "system",  "content": system},
            {"role": "user",    "content": user},
        ],
    }
    response = requests.post(_GROQ_URL, headers=_HEADERS, json=payload, timeout=30)
    if not response.ok:
        raise RuntimeError(
            f"Groq API error {response.status_code}: {response.text[:300]}"
        )
    return response.json()["choices"][0]["message"]["content"].strip()


# ── Call 1: PDF Parser ────────────────────────────────────────────────────────

def parse_pdf_text(raw_text: str) -> dict:
    """
    Send extracted PDF markdown to Groq. Expect a JSON object back.

    Returns:
        dict mapping parameter names to numeric values.
    Raises:
        ValueError if the model returns unparseable content.
        RuntimeError on API failure.
    """
    content = _chat(PARSER_SYSTEM_PROMPT, raw_text, temperature=0.0)

    # Strip accidental markdown fences if the model misbehaves
    if content.startswith("```"):
        content = content.split("```")[1]
        if content.startswith("json"):
            content = content[4:]

    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Parser returned non-JSON content. Raw: {content[:200]}"
        ) from exc

    if not isinstance(parsed, dict):
        raise ValueError("Parser returned a non-dict JSON value.")

    return parsed


# ── Call 2: Synthesizer ───────────────────────────────────────────────────────

def synthesize_findings(patient: dict, findings: list[dict]) -> str:
    """
    Send flagged rule-engine findings to Groq for plain-English synthesis.

    Args:
        patient  : {"first_name": str, "last_name": str, "age": int,
                    "sex_category": str}
        findings : list of flagged result dicts from rule_engine.run()

    Returns:
        Structured plain-English string with all ## sections.
    Raises:
        RuntimeError on API failure.
    """
    user_payload = json.dumps(
        {"patient": patient, "findings": findings},
        ensure_ascii=False,
        indent=2,
    )
    return _chat(SYNTHESIZER_SYSTEM_PROMPT, user_payload, temperature=0.3)
