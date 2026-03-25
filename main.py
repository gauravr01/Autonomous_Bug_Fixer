from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from dotenv import load_dotenv

from autonomous_bug_fixer.agent import AutonomousBugFixer
from autonomous_bug_fixer.config import Settings
from autonomous_bug_fixer.llm import LLMConnectionError


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Autonomous Bug Fixer Agent")
    parser.add_argument(
        "--repo",
        required=True,
        help="Path to target repository containing failing tests.",
    )
    parser.add_argument(
        "--log",
        default="run_logs/successful_run.log",
        help="Output run log path.",
    )
    return parser.parse_args()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    load_dotenv()
    args = parse_args()

    try:
        settings = Settings.from_env()
        fixer = AutonomousBugFixer(settings)
        repo_path = Path(args.repo).resolve()
        log_path = Path(args.log).resolve()
        status = fixer.run(repo_path=repo_path, log_path=log_path)
        print(json.dumps(status, indent=2))
        return 0 if status.get("success") else 1
    except LLMConnectionError as exc:
        logging.error("%s", exc)
        return 2
    except Exception as exc:
        logging.exception("Fatal error: %s", exc)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

