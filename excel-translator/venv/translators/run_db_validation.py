#!/usr/bin/env python3
"""
Rebuild the combined DB (optional), remove stray SQLite outputs, run pytest, and write a single TXT report
with logs plus a manual checklist section.
"""

from __future__ import annotations

import argparse
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUTPUTS = (ROOT / "outputs").resolve()
DEFAULT_DB = OUTPUTS / "combined_all.db"
DEFAULT_REPORT = OUTPUTS / "db_validation_report.txt"

KEEP_DB_NAMES = frozenset({"combined_all.db"})


def _cleanup_output_dbs() -> list[str]:
    removed: list[str] = []
    if not OUTPUTS.is_dir():
        return removed
    for p in sorted(OUTPUTS.glob("*.db")):
        if p.name in KEEP_DB_NAMES:
            continue
        try:
            p.unlink()
            removed.append(str(p))
        except OSError as e:
            removed.append(f"{p} (failed: {e})")
    return removed


def _rebuild_combined_db() -> None:
    subprocess.run(
        [sys.executable, str(HERE / "build_combined_db.py"), str(DEFAULT_DB)],
        cwd=str(HERE),
        check=True,
    )


def _run_pytest() -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(HERE / "tests"), "-v", "--tb=short", "--color=no"],
        cwd=str(HERE),
        capture_output=True,
        text=True,
    )
    out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    return proc.returncode, out


def _append_audit_summary() -> str:
    if not DEFAULT_DB.exists():
        return "No combined_all.db present; skipped charge-balance summary.\n"
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    from tests.charge_balance_lib import format_charge_balance_audit  # noqa: E402

    conn = sqlite3.connect(str(DEFAULT_DB))
    try:
        return format_charge_balance_audit(conn)
    finally:
        conn.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="Clean output DBs, optionally rebuild combined_all.db, run tests, write TXT report.")
    ap.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="Path to the human-readable report (default: venv/outputs/db_validation_report.txt)")
    ap.add_argument("--no-rebuild", action="store_true", help="Do not rebuild combined_all.db before tests")
    ap.add_argument("--no-clean", action="store_true", help="Do not delete stray *.db files under venv/outputs/")
    args = ap.parse_args()

    report_path: Path = args.report.resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)

    lines: list[str] = []
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines.append("=" * 72)
    lines.append(f"DATABASE VALIDATION REPORT — {ts}")
    lines.append("=" * 72)
    lines.append("")

    removed: list[str] = []
    if not args.no_clean:
        removed = _cleanup_output_dbs()
        lines.append("Stray SQLite files removed from venv/outputs (kept combined_all.db):")
        lines.extend(f"  - {r}" for r in removed) if removed else lines.append("  (none found)")
        lines.append("")

    if not args.no_rebuild:
        lines.append("Rebuilding combined_all.db from all configured inputs…")
        lines.append("")
        try:
            _rebuild_combined_db()
            lines.append("  OK: build_combined_db.py finished")
        except subprocess.CalledProcessError as e:
            lines.append(f"  FAILED: build exited with {e.returncode}")
            report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return e.returncode
        lines.append("")
    else:
        lines.append("Skipped combined DB rebuild (--no-rebuild).")
        lines.append("")

    lines.append("Running pytest (venv/translators/tests)…")
    lines.append("-" * 72)
    code, pytest_text = _run_pytest()
    lines.append(pytest_text.rstrip() or "(no pytest output)")
    lines.append("-" * 72)
    lines.append("")

    lines.append("CHARGE BALANCE SUMMARY (automated)")
    lines.append("-" * 72)
    try:
        lines.append(_append_audit_summary().rstrip())
    except Exception as e:
        lines.append(f"(audit summary failed: {e})")
    lines.append("")
    lines.append("")

    passed = code == 0
    only_combined = False
    if OUTPUTS.is_dir():
        dbs = list(OUTPUTS.glob("*.db"))
        only_combined = len(dbs) == 1 and dbs[0].name == "combined_all.db"
    lines.append("MANUAL CHECKLIST (edit this file to mark done: change [ ] to [x])")
    lines.append("-" * 72)
    lines.append(f"[{'x' if passed else ' '}] Automated pytest suite exited successfully (code {code}).")
    if args.no_clean:
        lines.append("[x] Output cleanup skipped (--no-clean); no databases were deleted by this run.")
    else:
        lines.append(f"[{'x' if removed else ' '}] Reviewed stray-database cleanup ({len(removed)} path(s) removed).")
    lines.append("[ ] Spot-checked charge balance failures (first rows in summary) against source spreadsheets.")
    lines.append(f"[{'x' if only_combined else ' '}] Confirmed combined_all.db is the only *.db under venv/outputs/ (auto: {'yes' if only_combined else 'no'}).")
    lines.append("[ ] Archived or backed up anything still needed from removed .db files.")
    lines.append("")
    lines.append(f"Report written to: {report_path}")
    lines.append("=" * 72)

    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(report_path)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
