# Autonomous Bug Fixer Agent — Presentation Document

---

## 1. What Is It?

An **AI-powered agent** that autonomously finds and fixes bugs in Python codebases — with zero human intervention.

**Input:** A repository with failing tests.
**Output:** A fully patched codebase where all tests pass.

The agent operates in a closed loop:
> **Run tests → Identify failures → Diagnose root cause → Generate fix → Apply patch → Verify → Repeat**

---

## 2. Why Does This Matter?

| Problem | Our Solution |
|---|---|
| Debugging is time-consuming and repetitive | Agent automates the entire diagnose → fix → verify cycle |
| Developers context-switch between writing and debugging | Agent handles debugging autonomously in the background |
| Bug fixes can introduce regressions | Agent re-runs the full test suite after every patch to catch regressions immediately |
| Manual debugging doesn't scale | Agent can process multiple failures in a single run with bounded cost |

---

## 3. Architecture (5 Components)

```
main.py          →  CLI entrypoint, loads config, launches agent
config.py        →  Validated settings from environment variables
tools.py         →  Deterministic tools: run pytest, parse failures, apply patches, rollback
llm.py           →  Gemini API adapter with structured JSON output + retry logic
agent.py         →  Core control loop: observe → diagnose → patch → verify → iterate
```

### Agent Loop (Per Iteration)

1. Run full `pytest` suite
2. Parse all `FAILED` lines into structured test objects
3. For each failure (up to 2 retries):
   - Build contextual prompt (traceback + relevant source files)
   - Ask Gemini for strict JSON: `{ analysis, confidence, patches[] }`
   - Apply patch(es) with safety checks
   - Run targeted test to verify
   - Rollback on failure
4. If any fix succeeded → restart full suite (catch regressions)
5. Exit when: all pass / no progress / max iterations / cost cap hit

---

## 4. The LLM Journey: Ollama → Gemini

### Phase 1: Ollama (Local LLM)

We initially used **Ollama** running `llama3.2:3b` locally.

| Aspect | Ollama Experience |
|---|---|
| **Speed** | Extremely slow — each LLM call took **minutes** on CPU |
| **Quality** | 3B model struggled with complex multi-file bug analysis |
| **Setup** | Required Ollama daemon running + model downloaded (~2GB) |
| **JSON output** | Had to pass JSON schema via `format` field; output was often malformed |
| **Timeout** | Needed 600s (10 min) timeout per call |
| **Practical result** | A single run could take **30+ minutes** and still fail to fix bugs |

### Phase 2: Google gemini-2.5-flash (Cloud API)

Switched to **Google gemini-2.5-flash** via the free-tier API.

| Aspect | Gemini Experience |
|---|---|
| **Speed** | Responses in **2–5 seconds** per call |
| **Quality** | Accurately diagnoses root causes with high confidence (1.0 on most fixes) |
| **Setup** | One API key from [aistudio.google.com](https://aistudio.google.com/apikey) — no local infra |
| **JSON output** | Native JSON mode (`response_mime_type` + `response_schema`) — schema enforced at API level |
| **Timeout** | 120s timeout (rarely needed) |
| **Practical result** | Full 6-bug run completed in **under 2 minutes**, all tests passing |

### Why gemini-2.5-flash Specifically?

1. **Free tier** — 15 requests/min, 1M+ tokens/min, 1500 requests/day at $0 cost
2. **Speed** — Cloud-hosted inference; no local GPU required
3. **Code intelligence** — Strong at understanding Python tracebacks, diagnosing bugs, and generating correct patches
4. **Native structured output** — API-level JSON schema enforcement eliminates parsing failures
5. **Rate-limit resilience** — Our client retries 429 errors with exponential backoff (5s → 40s)

---

## 5. Live Run Results

We ran the agent against a **sample FastAPI application** containing 6 intentionally planted bugs across 17 test cases.

### Bugs Found and Fixed

| # | Bug | Root Cause | File Fixed |
|---|---|---|---|
| 1 | **Off-by-one in pagination** | `list_items` used `start + size + 1` instead of `start + size` | `service.py` |
| 2 | **Missing empty-name validation** | `create_item` accepted `name=""` — no ValueError raised | `service.py` |
| 3 | **SQL injection vulnerability** | `authenticate()` used string concatenation instead of parameterized queries | `security.py` |
| 4 | **Missing await on async call** | `enrich_item_async` coroutine was not awaited — caused serialization error | `main.py` |
| 5 | **Hardcoded tag field** | `to_api_item` set `tag=""` instead of reading from DB row | `service.py` |
| 6 | **Database connection leak** | `leak_ping` opened a connection but never closed it | `db.py` |

### Run Metrics

| Metric | Value |
|---|---|
| **Starting failures** | 6 out of 17 tests |
| **Final result** | All 17 tests passing |
| **Iterations** | 5 |
| **Total prompt tokens** | 79,512 |
| **Total completion tokens** | 17,926 |
| **Estimated cost** | $0.023 (effectively $0 on free tier) |
| **Model confidence** | 1.0 on every successful patch |

### Iteration Breakdown

| Iteration | Failures | Fixed | Bug Resolved |
|---|---|---|---|
| 1 | 6 | 1 | Off-by-one pagination |
| 2 | 5 | 1 | Empty name validation |
| 3 | 4 | 1 | SQL injection |
| 4 | 3 | 2 | Missing await + tag field + connection leak |
| 5 | 0 | — | All tests pass |

---

## 6. Key Design Decisions

| Decision | Rationale |
|---|---|
| **Full-file patches** (not diffs) | Avoids hunk-apply failures; LLM outputs complete file content |
| **Per-test verification** | Each patch is tested in isolation before keeping it |
| **Automatic rollback** | If a patch breaks the targeted test, original file is restored immediately |
| **Low temperature (0.1)** | Reduces randomness in generated fixes — more deterministic patches |
| **Cost cap ($5 default)** | Hard budget limit prevents runaway token usage |
| **Exponential backoff on 429s** | Handles free-tier rate limits gracefully without crashing |

---

## 7. Safety Guardrails

- **Partial-file rejection**: If `new_content` is < 60% of the original file size, it's rejected as likely a snippet, not a full rewrite.
- **Off-target detection**: Patches are checked against the failing test name to avoid unrelated changes.
- **Schema validation**: LLM output must match the exact JSON schema; invalid responses trigger a repair prompt.
- **Rollback-first**: Files are always backed up before patching; restored on any failure.
- **Budget enforcement**: Token usage is tracked and the run stops if cost exceeds the cap.

---

## 8. Tech Stack

| Component | Technology |
|---|---|
| Language | Python 3.10+ |
| LLM | Google gemini-2.5-flash (free tier) |
| SDK | `google-genai` |
| Test runner | `pytest` |
| Target app | FastAPI + SQLite |
| Config | `.env` + `python-dotenv` |

---

## 9. How to Run

```bash
# Setup
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Set API key in .env
GEMINI_API_KEY=your_key_here

# Run
python3 main.py --repo ./sample_buggy_repo --log run_logs/successful_run.log
```

---

## 10. Future Improvements

| Improvement | Impact |
|---|---|
| AST/symbol-aware file retrieval | More precise context → better patches |
| Unified diff patches | Smaller payloads → faster, cheaper LLM calls |
| Multi-agent decomposition | Separate diagnoser / patcher / verifier agents |
| Static analysis gate (`ruff`, `mypy`) | Catch issues before running tests |
| Flake-resistant verification | Statistical confidence on flaky tests |
| Support for multiple languages | Extend beyond Python to JS/TS, Go, etc. |

---

## Key Takeaway

> A single `python3 main.py --repo ./sample_buggy_repo` command fixed **6 bugs** across **4 files** in **5 iterations** — fully autonomously, at **zero cost**, in **under 2 minutes**.
