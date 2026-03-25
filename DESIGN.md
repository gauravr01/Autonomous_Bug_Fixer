# Design: Autonomous Bug Fixer Agent

## Architecture Overview
The system is a single-process coordinator with five core components:

1. `main.py` (entrypoint)
   - Parses runtime args (`--repo`, `--log`), loads env config, starts agent.
2. `config.py`
   - Centralized validated runtime settings (model, retry limits, cost budget).
3. `tools.py`
   - Deterministic execution tools: run pytest, parse failures, gather snippets, apply patches, rollback.
4. `llm.py`
   - Thin Gemini API adapter returning text + token usage, with built-in 429 retry.
5. `agent.py`
   - Core control loop: observe → diagnose → patch → verify → iterate.

## Agent Loop and Control Flow
Per iteration:
1. Run full suite (`pytest -q --tb=short`).
2. Parse all `FAILED ...` lines into structured failing tests.
3. For each failure (bounded retries):
   - Build contextual prompt from traceback + likely-relevant source files.
   - Ask model for strict JSON containing confidence + full-file patch payload(s).
   - Apply patch(es) with safety checks.
   - Run targeted test for that failure.
   - If targeted test still fails, rollback and retry.
4. If at least one fix succeeded, restart full-suite iteration to detect regressions quickly.
5. Exit when:
   - all tests pass, or
   - no progress in an iteration, or
   - max iterations reached, or
   - cost budget exceeded.

## Tool / Function Design
- `run_pytest`: subprocess wrapper with timeout and captured stdout/stderr.
- `parse_failing_tests`: lightweight parser for stable pytest failure line format.
- `collect_relevant_file_snippets`: compact retrieval of test + source context.
- `apply_file_patch`: safe path validation + atomic file write behavior.
- backup/restore utilities: in-memory rollback for failed patch attempts.

## Retry and Recovery Strategy
- Retry granularity: per failing test (`ABF_MAX_FIX_ATTEMPTS`).
- Recovery mechanism: backup original file contents before patch; restore on failure.
- Churn prevention: stop if no fix is verified in an iteration.
- Regression control: after any verified fix, next cycle runs complete suite.

## LLM Selection Rationale
- **Provider**: Google Gemini API (free tier) via the `google-genai` SDK.
- **Model**: `gemini-2.5-flash` — chosen for its zero-cost free tier (15 RPM, 1M+ TPM, 1500 RPD), fast cloud inference (seconds vs minutes with local Ollama), and strong code understanding.
- **Structured output**: Gemini's native JSON mode (`response_mime_type="application/json"` + `response_schema`) enforces the exact patch schema at the API level, eliminating fragile regex/parse fallbacks.
- **Low temperature** (`0.1`) reduces patch variance and retry waste.
- **Rate-limit resilience**: `llm.py` retries 429/RESOURCE_EXHAUSTED errors with exponential backoff (5s base, up to 5 attempts) to handle free-tier per-minute bursts gracefully.
- **Cost tracking** is first-class with hard cap (`ABF_MAX_COST_USD`, default `$5`). Gemini free-tier cost is effectively $0 but the tracker remains for future paid-tier use.

## Observability and Run Trace
- Every major state transition is logged:
  - test execution outcomes
  - selected failing node ID
  - per-attempt model usage + confidence
  - patch apply/rollback decisions
  - terminal status and unresolved failures
- Trace is persisted to a plain-text run log for auditability and replay.

## Improvements With More Time
- AST/symbol-aware retrieval instead of heuristic file sampling.
- Unified diff patch output + precise hunk application.
- Multi-agent decomposition (diagnoser/patcher/verifier) with arbitration.
- Flake-resistant verification strategy (rerun + statistical confidence).
- Optional static checks (`ruff`, `mypy`) in verification gate.

