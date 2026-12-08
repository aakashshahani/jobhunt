"""Thin Anthropic client wrapper shared by scoring / tailoring / outreach.

Activates when ANTHROPIC_API_KEY is set; otherwise available()==False and
callers skip gracefully.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger("jobhunt.llm")

# Model ids (see the claude-api reference). Cheap model for high-volume scoring,
# stronger model for generation (resumes / outreach).
SCORING_MODEL = os.environ.get("JOBHUNT_SCORING_MODEL", "claude-haiku-4-5-20251001")
GEN_MODEL = os.environ.get("JOBHUNT_GEN_MODEL", "claude-sonnet-4-6")


def available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def complete(prompt: str, model: str = GEN_MODEL, max_tokens: int = 4000,
             system: str | None = None, temperature: float = 0.0) -> str:
    """Single-turn completion; returns the text. Raises if key missing."""
    import anthropic  # lazy
    client = anthropic.Anthropic()
    kwargs = {
        "model": model,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        kwargs["system"] = system
    resp = client.messages.create(**kwargs)
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
