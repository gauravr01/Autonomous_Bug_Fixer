from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    model: str
    gemini_api_key: str
    gemini_timeout_sec: int
    max_snippet_chars: int
    max_iterations: int
    max_fix_attempts_per_failure: int
    max_cost_usd: float

    @staticmethod
    def from_env() -> "Settings":
        model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
        gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not gemini_api_key:
            raise ValueError("GEMINI_API_KEY is required. Get one free at https://aistudio.google.com/apikey")
        gemini_timeout_sec = int(os.getenv("GEMINI_TIMEOUT_SEC", "120"))
        if gemini_timeout_sec < 10:
            raise ValueError("GEMINI_TIMEOUT_SEC must be >= 10.")
        max_snippet_chars = int(os.getenv("ABF_MAX_SNIPPET_CHARS", "8000"))
        if max_snippet_chars < 2000:
            raise ValueError("ABF_MAX_SNIPPET_CHARS must be >= 2000.")
        max_iterations = int(os.getenv("ABF_MAX_ITERATIONS", "20"))
        max_fix_attempts_per_failure = int(os.getenv("ABF_MAX_FIX_ATTEMPTS", "2"))
        max_cost_usd = float(os.getenv("ABF_MAX_COST_USD", "5.0"))

        if max_iterations < 1:
            raise ValueError("ABF_MAX_ITERATIONS must be >= 1.")
        if max_fix_attempts_per_failure < 1:
            raise ValueError("ABF_MAX_FIX_ATTEMPTS must be >= 1.")
        if max_cost_usd <= 0:
            raise ValueError("ABF_MAX_COST_USD must be > 0.")

        return Settings(
            model=model,
            gemini_api_key=gemini_api_key,
            gemini_timeout_sec=gemini_timeout_sec,
            max_snippet_chars=max_snippet_chars,
            max_iterations=max_iterations,
            max_fix_attempts_per_failure=max_fix_attempts_per_failure,
            max_cost_usd=max_cost_usd,
        )
