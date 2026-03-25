# Sample Buggy Repo (FastAPI + SQLite)

This repository is intentionally buggy for autonomous bug-fixer evaluation.

- Stack: FastAPI, SQLite, pytest
- Tests: 22 total
- Expected failing tests initially: 6

## Run
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest -q
```

