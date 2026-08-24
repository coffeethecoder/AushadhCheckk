"""OpenRouter client — server-side only (CLAUDE.md §3.6).

The API key never leaves this process. There is no proxy endpoint that forwards
an arbitrary prompt, and nothing user-supplied is ever concatenated into one:
the only caller passes a value that already exists in our own registry.

**Everything this returns is untrusted input.** The model is a text generator
reading text we did not author; its output is parsed against a strict schema by
the caller and discarded if it does not conform. It is never evaluated,
executed, or interpolated into a query or a shell command.

An empty `OPENROUTER_API_KEY` disables the client entirely, which is the default
and is a supported way to run: the caller degrades to no explanation rather than
to an error.
"""

import logging
from dataclasses import dataclass

import httpx

from app.config import settings

logger = logging.getLogger("aushadhcheck.llm")


class LLMUnavailableError(Exception):
    """The model could not be reached, refused, or answered too slowly."""


@dataclass
class Completion:
    """A model response plus what it cost, so spend can be tracked per run."""

    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class OpenRouterClient:
    """Minimal chat-completions client with hard caps on time, size and retries."""

    def __init__(self) -> None:
        self._warned_disabled = False

    @property
    def enabled(self) -> bool:
        """Whether a key is configured at all."""
        return bool(settings.OPENROUTER_API_KEY)

    async def complete(
        self,
        *,
        system: str,
        user: str,
        timeout: float | None = None,
        max_tokens: int | None = None,
    ) -> Completion:
        """One completion. Raises `LLMUnavailableError` on any failure.

        Deliberately no retry. A retry on a timeout doubles the latency budget
        of whatever is waiting, and this sits in a request path with a two-second
        claim attached to it. A missing explanation is a far better outcome than
        a slow verdict.
        """
        if not self.enabled:
            if not self._warned_disabled:
                logger.info("llm.disabled: no OPENROUTER_API_KEY configured")
                self._warned_disabled = True
            raise LLMUnavailableError("Explanations are not configured.")

        payload = {
            "model": settings.OPENROUTER_MODEL,
            "max_tokens": max_tokens or settings.OPENROUTER_MAX_TOKENS,
            # Deterministic-ish: the same NSQ reason should not produce a
            # different explanation for two users looking at the same recall.
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }

        try:
            async with httpx.AsyncClient(
                timeout=timeout or settings.OPENROUTER_TIMEOUT_SECONDS
            ) as client:
                response = await client.post(
                    f"{settings.OPENROUTER_BASE_URL.rstrip('/')}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
        except httpx.TimeoutException as exc:
            logger.warning("llm.timeout model=%s", settings.OPENROUTER_MODEL)
            raise LLMUnavailableError("The explanation service took too long.") from exc
        except httpx.HTTPError as exc:
            # Log the failure class only. A response body from a provider can
            # echo the prompt, and the key is in the request headers (§3.9).
            logger.warning("llm.error type=%s", type(exc).__name__)
            raise LLMUnavailableError("The explanation service is unavailable.") from exc

        try:
            text = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            logger.warning("llm.malformed_response")
            raise LLMUnavailableError("The explanation service returned nothing usable.") from exc

        if not isinstance(text, str) or not text.strip():
            raise LLMUnavailableError("The explanation service returned nothing usable.")

        usage = body.get("usage") or {}
        completion = Completion(
            text=text.strip(),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
        )
        # Spend is logged per call so a runaway loop is visible in the logs
        # rather than only on the invoice (§3.6).
        logger.info(
            "llm.completion model=%s prompt_tokens=%d completion_tokens=%d",
            settings.OPENROUTER_MODEL,
            completion.prompt_tokens,
            completion.completion_tokens,
        )
        return completion


openrouter_client = OpenRouterClient()
