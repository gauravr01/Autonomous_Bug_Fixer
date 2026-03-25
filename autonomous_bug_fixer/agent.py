from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings
from .llm import LLMClient
from .tools import (
    FailingTest,
    apply_file_patch,
    backup_file,
    collect_relevant_file_snippets,
    parse_failing_tests,
    parse_json_from_text,
    restore_file,
    run_pytest,
    write_text,
)

LOGGER = logging.getLogger(__name__)


def _preview(text: str, limit: int = 500) -> str:
    compact = " ".join((text or "").split())
    if len(compact) <= limit:
        return compact
    return compact[:limit] + "...(truncated)"


@dataclass
class CostTracker:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_cost_usd: float = 0.0
    # Conservative defaults. Update as needed.
    input_cost_per_1k: float = 0.00015
    output_cost_per_1k: float = 0.00060

    def add_usage(self, prompt_tokens: int, completion_tokens: int) -> None:
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens
        self.total_cost_usd += (prompt_tokens / 1000) * self.input_cost_per_1k
        self.total_cost_usd += (completion_tokens / 1000) * self.output_cost_per_1k


@dataclass
class RunTrace:
    lines: list[str] = field(default_factory=list)

    def log(self, message: str) -> None:
        self.lines.append(message)
        LOGGER.info(message)

    def save(self, path: Path) -> None:
        write_text(path, "\n".join(self.lines) + "\n")


SYSTEM_PROMPT = """You are a senior Python debugging agent.
Return STRICT JSON with this schema:
{
  "analysis": "short root cause",
  "confidence": 0.0-1.0,
  "patches": [
    {
      "relative_path": "path/from/repo/root.py",
      "new_content": "full file content"
    }
  ]
}
Rules:
- Keep changes minimal and targeted.
- Preserve existing behavior except for the failing bug.
- Add input validation and proper error handling when needed.
- If uncertain, return empty patches.
- Return JSON only, no markdown and no prose outside JSON.
- "new_content" must be the complete file content, not a snippet.
- "analysis" must explain why the fix addresses the exact failing test assertion.
"""

SCHEMA_REPAIR_PROMPT = """Your previous response did not match the required schema.
Return STRICT JSON only with this exact schema:
{
  "analysis": "short root cause",
  "confidence": 0.0,
  "patches": [
    {
      "relative_path": "path/from/repo/root.py",
      "new_content": "full file content"
    }
  ]
}
Do not return any additional keys.
"""


class AutonomousBugFixer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.llm = LLMClient(
            api_key=settings.gemini_api_key,
            model=settings.model,
            timeout_sec=settings.gemini_timeout_sec,
        )
        self.cost = CostTracker()
        self.trace = RunTrace()

    def _build_prompt(
        self,
        repo_path: Path,
        failing_test: FailingTest,
        pytest_output: str,
    ) -> str:
        snippets = collect_relevant_file_snippets(
            repo_path,
            failing_test.nodeid,
            max_chars=self.settings.max_snippet_chars,
        )
        return (
            f"Repository: {repo_path}\n"
            f"Failing test: {failing_test.nodeid}\n"
            f"Failure summary: {failing_test.summary_line}\n\n"
            f"Pytest output:\n{pytest_output}\n\n"
            f"Relevant files:\n{snippets}\n\n"
            "Generate the fix now."
        )

    def _validate_payload(self, payload: dict, repo_path: Path, failing_test: FailingTest) -> tuple[bool, str]:
        if not isinstance(payload, dict):
            return False, "payload is not a JSON object"
        allowed = {"analysis", "confidence", "patches"}
        extra = set(payload.keys()) - allowed
        if extra:
            return False, f"unexpected keys: {sorted(extra)}"
        confidence_raw = payload.get("confidence", 0.0)
        try:
            confidence = float(confidence_raw)
        except (TypeError, ValueError):
            return False, "confidence must be numeric"
        if confidence < 0.0 or confidence > 1.0:
            return False, "confidence must be between 0.0 and 1.0"
        if "patches" not in payload or not isinstance(payload.get("patches"), list):
            return False, "missing or invalid patches list"
        test_name = failing_test.nodeid.split("::")[-1].lower()
        focus_tokens = [t for t in test_name.split("_") if len(t) >= 4 and t not in {"test", "should"}]
        for idx, patch in enumerate(payload["patches"]):
            if not isinstance(patch, dict):
                return False, f"patch[{idx}] is not an object"
            if set(patch.keys()) != {"relative_path", "new_content"}:
                return False, f"patch[{idx}] keys invalid"
            rel = str(patch.get("relative_path", "")).strip()
            if not rel:
                return False, f"patch[{idx}] relative_path empty"
            new_content = str(patch.get("new_content", ""))
            target = repo_path / rel
            if target.exists():
                old_content = backup_file(target)
                # Guardrail: reject likely snippets disguised as full file rewrites.
                if len(new_content) < int(len(old_content) * 0.6):
                    return False, f"patch[{idx}] new_content appears partial"
            hay = f"{rel.lower()} {new_content.lower()}"
            if focus_tokens and not any(token in hay for token in focus_tokens):
                return False, f"patch[{idx}] appears off-target for failing test"
        return True, ""

    def run(self, repo_path: Path, log_path: Path) -> dict:
        if not repo_path.exists() or not repo_path.is_dir():
            raise ValueError(f"Repository path does not exist: {repo_path}")

        self.trace.log(f"Starting run for: {repo_path}")
        final_status = {
            "success": False,
            "iterations": 0,
            "remaining_failures": [],
            "cost_usd": 0.0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }

        for iteration in range(1, self.settings.max_iterations + 1):
            final_status["iterations"] = iteration
            self.trace.log(f"\n=== Iteration {iteration} ===")

            result = run_pytest(repo_path)
            output = (result.stdout or "") + "\n" + (result.stderr or "")
            failures = parse_failing_tests(output)
            self.trace.log(f"pytest return code={result.returncode}; failures={len(failures)}")

            if result.returncode == 0:
                self.trace.log("All tests passed.")
                final_status["success"] = True
                break

            if not failures:
                self.trace.log("No parsable failures found; stopping.")
                break

            fixed_any = False
            for failing in failures:
                self.trace.log(f"Handling failure: {failing.nodeid}")
                attempts = 0
                while attempts < self.settings.max_fix_attempts_per_failure:
                    attempts += 1
                    self.trace.log(f"Attempt {attempts} for {failing.nodeid}")
                    prompt = self._build_prompt(repo_path, failing, output)

                    llm_result = self.llm.complete(SYSTEM_PROMPT, prompt)
                    self.cost.add_usage(llm_result.prompt_tokens, llm_result.completion_tokens)
                    self.trace.log(
                        f"LLM usage: in={llm_result.prompt_tokens}, out={llm_result.completion_tokens}, "
                        f"cost~${self.cost.total_cost_usd:.4f}"
                    )
                    self.trace.log(f"LLM raw preview: {_preview(llm_result.content)}")

                    if self.cost.total_cost_usd > self.settings.max_cost_usd:
                        self.trace.log("Cost limit exceeded; stopping.")
                        final_status["remaining_failures"] = [f.nodeid for f in failures]
                        self._write_final_status(final_status, log_path)
                        return final_status

                    try:
                        payload = parse_json_from_text(llm_result.content)
                    except Exception as exc:
                        self.trace.log(
                            f"Invalid LLM JSON output: {exc}; raw={_preview(llm_result.content)}"
                        )
                        continue

                    valid, reason = self._validate_payload(payload, repo_path, failing)
                    if not valid:
                        self.trace.log(f"Invalid payload schema: {reason}; retrying with repair prompt.")
                        repair_input = (
                            f"{SCHEMA_REPAIR_PROMPT}\n\n"
                            f"Original task prompt:\n{prompt}\n\n"
                            f"Previous model output:\n{llm_result.content}"
                        )
                        repair_result = self.llm.complete(SYSTEM_PROMPT, repair_input)
                        self.cost.add_usage(
                            repair_result.prompt_tokens,
                            repair_result.completion_tokens,
                        )
                        self.trace.log(
                            f"Repair LLM usage: in={repair_result.prompt_tokens}, "
                            f"out={repair_result.completion_tokens}, cost~${self.cost.total_cost_usd:.4f}"
                        )
                        self.trace.log(f"Repair raw preview: {_preview(repair_result.content)}")
                        try:
                            payload = parse_json_from_text(repair_result.content)
                        except Exception as exc:
                            self.trace.log(f"Repair JSON invalid: {exc}")
                            continue
                        valid, reason = self._validate_payload(payload, repo_path, failing)
                        if not valid:
                            self.trace.log(f"Repair schema still invalid: {reason}")
                            continue

                    patches = payload.get("patches", [])
                    confidence = float(payload.get("confidence", 0.0))
                    self.trace.log(f"Model confidence={confidence:.2f}; patches={len(patches)}")
                    if "analysis" in payload:
                        self.trace.log(f"Model analysis: {_preview(str(payload.get('analysis', '')))}")

                    if not patches:
                        continue

                    backups: list[tuple[Path, str]] = []
                    try:
                        for p in patches:
                            rel = str(p["relative_path"])
                            new_content = str(p["new_content"])
                            target = repo_path / rel
                            if target.exists():
                                backups.append((target, backup_file(target)))
                            apply_file_patch(repo_path, rel, new_content)
                        verify = run_pytest(repo_path, extra_args=[failing.nodeid])
                        verify_output = (verify.stdout or "") + "\n" + (verify.stderr or "")
                        if verify.returncode == 0:
                            self.trace.log(f"Patch verified for {failing.nodeid}")
                            fixed_any = True
                            break
                        self.trace.log("Patch did not fix failure; rolling back.")
                        for path, content in backups:
                            restore_file(path, content)
                    except Exception as exc:
                        self.trace.log(f"Patch apply error: {exc}; rolling back.")
                        for path, content in backups:
                            restore_file(path, content)
                        continue

                if fixed_any:
                    # Re-run whole suite on next outer iteration.
                    break

            if not fixed_any:
                self.trace.log("No progress this iteration; stopping to avoid churn.")
                final_status["remaining_failures"] = [f.nodeid for f in failures]
                break

        final_status["cost_usd"] = round(self.cost.total_cost_usd, 5)
        final_status["prompt_tokens"] = self.cost.prompt_tokens
        final_status["completion_tokens"] = self.cost.completion_tokens
        if not final_status["success"] and not final_status["remaining_failures"]:
            # Best effort final snapshot.
            result = run_pytest(repo_path)
            output = (result.stdout or "") + "\n" + (result.stderr or "")
            final_status["remaining_failures"] = [f.nodeid for f in parse_failing_tests(output)]
        self._write_final_status(final_status, log_path)
        return final_status

    def _write_final_status(self, final_status: dict, log_path: Path) -> None:
        self.trace.log("\n=== Final Status ===")
        self.trace.log(json.dumps(final_status, indent=2))
        self.trace.save(log_path)

