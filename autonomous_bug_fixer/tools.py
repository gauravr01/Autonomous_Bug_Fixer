from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass
class CommandResult:
    command: list[str]
    returncode: int
    stdout: str
    stderr: str
    duration_sec: float


@dataclass
class FailingTest:
    nodeid: str
    summary_line: str


def run_command(command: list[str], cwd: Path, timeout_sec: int = 300) -> CommandResult:
    start = time.time()
    proc = subprocess.run(
        command,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout_sec,
    )
    return CommandResult(
        command=command,
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
        duration_sec=time.time() - start,
    )


def run_pytest(cwd: Path, extra_args: Iterable[str] | None = None) -> CommandResult:
    args = ["pytest", "-q", "--tb=short"]
    if extra_args:
        args.extend(extra_args)
    return run_command(args, cwd=cwd, timeout_sec=600)


def parse_failing_tests(pytest_output: str) -> list[FailingTest]:
    failures: list[FailingTest] = []
    for line in pytest_output.splitlines():
        # Example: FAILED tests/test_api.py::test_xxx - AssertionError: ...
        if line.startswith("FAILED "):
            raw = line[len("FAILED ") :].strip()
            nodeid = raw.split(" - ", 1)[0].strip()
            if "::" in nodeid:
                failures.append(FailingTest(nodeid=nodeid, summary_line=line))
    return failures


def collect_relevant_file_snippets(cwd: Path, test_nodeid: str, max_chars: int = 12000) -> str:
    test_file = test_nodeid.split("::", 1)[0]
    test_path = cwd / test_file
    snippets: list[str] = []

    if test_path.exists():
        test_content = test_path.read_text(encoding="utf-8", errors="replace")
        snippets.append(f"### {test_file}\n{test_content}")

    # Prioritize likely relevant files for smaller local models.
    candidates = [cwd / "app" / "main.py", cwd / "app" / "service.py", cwd / "app" / "security.py", cwd / "app" / "db.py", cwd / "app" / "models.py", cwd / "main.py"]

    # Add a few remaining files deterministically as fallback context.
    fallback_files: list[Path] = []
    for package_dir_name in ("app", "src"):
        package_dir = cwd / package_dir_name
        if not package_dir.exists() or not package_dir.is_dir():
            continue
        for py in sorted(package_dir.rglob("*.py")):
            if py == test_path:
                continue
            fallback_files.append(py)
    candidates.extend(fallback_files)

    seen: set[str] = set()
    total = 0
    for path in candidates:
        if not path.exists() or not path.is_file():
            continue
        key = str(path.resolve())
        if key in seen:
            continue
        seen.add(key)
        rel = str(path.relative_to(cwd))
        content = path.read_text(encoding="utf-8", errors="replace")
        chunk = f"### {rel}\n{content}\n"
        if total + len(chunk) > max_chars:
            remaining = max_chars - total
            if remaining > 0:
                snippets.append(chunk[:remaining])
            break
        snippets.append(chunk)
        total += len(chunk)

    return "\n".join(snippets)


def parse_json_from_text(text: str) -> dict:
    # Accept direct JSON, fenced JSON, or first JSON object embedded in text.
    text = text.strip()
    if not text:
        raise ValueError("Empty model output.")

    if text.startswith("```"):
        match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
        if match:
            text = match.group(1).strip()

    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    if start == -1:
        raise ValueError("No JSON object found in model output.")

    depth = 0
    end = -1
    for idx in range(start, len(text)):
        char = text[idx]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = idx
                break
    if end == -1:
        raise ValueError("Unterminated JSON object in model output.")

    candidate = text[start : end + 1].strip()
    parsed = json.loads(candidate)
    if not isinstance(parsed, dict):
        raise ValueError("Top-level JSON must be an object.")
    return parsed


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def backup_file(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def restore_file(path: Path, backup_content: str) -> None:
    path.write_text(backup_content, encoding="utf-8")


def apply_file_patch(cwd: Path, relative_path: str, new_content: str) -> None:
    safe_rel = relative_path.strip().replace("\\", "/")
    if not safe_rel or safe_rel.startswith("/") or ".." in safe_rel.split("/"):
        raise ValueError(f"Unsafe relative path: {relative_path}")
    target = cwd / safe_rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new_content, encoding="utf-8")


def repo_name_from_path(path: Path) -> str:
    return os.path.basename(path.resolve())

