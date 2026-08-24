"""Schemas for the NSQ-reason explanation endpoint (P17)."""

from typing import Literal

from pydantic import Field

from app.schemas.verification import CamelModel

# Matches the service cap. An NSQ reason is a sentence, not a document, and a
# generous limit here would be the seam through which this becomes a general
# text endpoint with a language model behind it (CLAUDE.md §3.6).
REASON_MAX = 300


class ExplainRequest(CamelModel):
    """A finding to explain.

    `reason` must already exist in our registry — the service checks. This is
    deliberately not free text: there is no general chat endpoint here.
    """

    reason: str = Field(min_length=1, max_length=REASON_MAX)
    language: Literal["en", "hi", "mr"] = "en"


class ExplainResponse(CamelModel):
    """The gloss, or nothing.

    `explanation` is null whenever we cannot produce one we trust — no key
    configured, the model unavailable, or a response that failed validation.
    The UI shows the original finding without a gloss; it never shows an
    apology or a placeholder.
    """

    explanation: str | None = None
    language: str = "en"
