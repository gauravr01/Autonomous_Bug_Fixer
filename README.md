# Autonomous Bug Fixer Agent

Autonomous agent that loops over `pytest` failures, localizes root cause, generates and applies targeted patches, validates fixes, and retries until tests pass (or exits with a clear failure report).

## Features
- Runs full test suite and parses failing test node IDs.
- Uses LLM-guided diagnosis + patch generation.
- Applies minimal file-level patches with rollback on failed attempts.
- Verifies each candidate fix by re-running the affected test first.
- Tracks token usage and estimated cost (budget-capped).
- Writes a detailed execution trace log for auditability.

## LLM: Google Gemini 2.5 Flash
The agent uses **Google Gemini 2.5 Flash** (`gemini-2.5-flash`) via the free-tier API.

**Why this model:**
- **Free tier** — 15 RPM, 1M+ TPM, 1500 RPD at zero cost.
- **Fast inference** — cloud-hosted; responses arrive in seconds (vs minutes with local Ollama).
- **Strong at code** — reliable structured JSON output and accurate bug-fix patches.
- **Native JSON mode** — `response_mime_type="application/json"` with `response_schema` enforces valid output without extra parsing hacks.
- **Built-in rate-limit retry** — the client retries 429s with exponential backoff (5s → 40s, up to 5 attempts).

## Setup
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create `.env` (get a free API key at https://aistudio.google.com/apikey):
```bash
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-2.5-flash
GEMINI_TIMEOUT_SEC=120
ABF_MAX_SNIPPET_CHARS=6000
ABF_MAX_ITERATIONS=20
ABF_MAX_FIX_ATTEMPTS=2
ABF_MAX_COST_USD=5
```

## Single Command Run
```bash
python3 main.py --repo ./sample_buggy_repo --log run_logs/successful_run.log
```

## Outputs
- Exit code `0`: all tests pass.
- Exit code `1`: unresolved failures remain.
- Run trace: `run_logs/successful_run.log`
- Final JSON status printed to stdout:
  - `success`
  - `iterations`
  - `remaining_failures`
  - `cost_usd`
  - `prompt_tokens`
  - `completion_tokens`

