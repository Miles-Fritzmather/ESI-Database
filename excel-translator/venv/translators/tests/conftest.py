from __future__ import annotations

import os
from pathlib import Path

import pytest

TRANSLATORS_DIR = Path(__file__).resolve().parent.parent
DEFAULT_COMBINED = (TRANSLATORS_DIR / "../outputs/combined_all.db").resolve()


@pytest.fixture(scope="session")
def combined_db_path() -> Path:
    env = os.environ.get("PYTEST_COMBINED_DB")
    if env:
        p = Path(env).expanduser().resolve()
        if not p.exists():
            pytest.skip(f"PYTEST_COMBINED_DB does not exist: {p}")
        return p
    if DEFAULT_COMBINED.exists():
        return DEFAULT_COMBINED
    pytest.skip(
        f"No combined DB at {DEFAULT_COMBINED}. Run:\n"
        f"  python {TRANSLATORS_DIR / 'run_db_validation.py'}\n"
        f"  (or: python {TRANSLATORS_DIR / 'build_combined_db.py'})\n"
        "or set PYTEST_COMBINED_DB to an existing SQLite file."
    )
