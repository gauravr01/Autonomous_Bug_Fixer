from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from google import genai
from google.genai import types

LOGGER = logging.getLogger(__name__)

_MAX_RETRIES = 4
_BASE_DELAY_SEC = 5


@dataclass
class LLMResult:
    content: str
    prompt_tokens: int
    completion_tokens: int


class LLMConnectionError(RuntimeError):
    """Raised when the LLM API is unreachable or misconfigured."""


_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "analysis": {"type": "string"},
        "confidence": {"type": "number"},
        "patches": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "relative_path": {"type": "string"},
                    "new_content": {"type": "string"},
                },
                "required": ["relative_path", "new_content"],
            },
        },
    },
    "required": ["analysis", "confidence", "patches"],
}


class LLMClient:
    def __init__(self, api_key: str, model: str, timeout_sec: int) -> None:
        self._model_name = model
        self._timeout_sec = timeout_sec
        self._client = genai.Client(api_key=api_key)

    def complete(self, system_prompt: str, user_prompt: str) -> LLMResult:
        last_exc: Exception | None = None
        for attempt in range(_MAX_RETRIES + 1):
            try:
                response = self._client.models.generate_content(
                    model=self._model_name,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        response_schema=_RESPONSE_SCHEMA,
                        temperature=0.1,
                        http_options=types.HttpOptions(timeout=self._timeout_sec * 1000),
                    ),
                )
                content = (response.text or "").strip()
                usage = response.usage_metadata
                prompt_tokens = getattr(usage, "prompt_token_count", 0) or 0
                completion_tokens = getattr(usage, "candidates_token_count", 0) or 0
                return LLMResult(
                    content=content,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )
            except Exception as exc:
                last_exc = exc
                if "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc):
                    delay = _BASE_DELAY_SEC * (2 ** attempt)
                    LOGGER.warning(
                        "Rate limited (attempt %d/%d). Retrying in %ds...",
                        attempt + 1, _MAX_RETRIES + 1, delay,
                    )
                    time.sleep(delay)
                    continue
                raise LLMConnectionError(
                    f"Gemini API call failed for model '{self._model_name}': {exc}"
                ) from exc

        raise LLMConnectionError(
            f"Gemini API rate limit exhausted after {_MAX_RETRIES + 1} attempts "
            f"for model '{self._model_name}': {last_exc}"
        ) from last_exc
