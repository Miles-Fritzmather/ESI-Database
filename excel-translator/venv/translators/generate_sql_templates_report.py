#!/usr/bin/env python3
"""Run template SQL queries against combined_all.db and write SQL + results to outputs/."""

from __future__ import annotations

import sqlite3
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = (HERE / "../outputs/combined_all.db").resolve()
OUT = (HERE / "../outputs/sql_query_templates_and_results.md").resolve()

QUERIES: list[tuple[str, str]] = [
    (
        "Q1 — Boggy Creek: all lab-measured rows (2000–2002 inclusive)",
        """
        SELECT
          s.sample_key,
          si.site_name,
          s.sample_datetime,
          l.lab_name,
          lr.analyte,
          lr.value,
          lr.unit,
          ls.report_reference
        FROM lab_results lr
        JOIN lab_submissions ls ON lr.lab_submission_id = ls.lab_submission_id
        JOIN labs l ON ls.lab_id = l.lab_id
        JOIN samples s ON ls.sample_id = s.sample_id
        JOIN sites si ON s.site_id = si.site_id
        WHERE si.watershed = 'Boggy Creek'
          AND s.sample_key LIKE 'boggy|%'
          AND s.sample_datetime >= '2000-01-01T00:00:00'
          AND s.sample_datetime <  '2003-01-01T00:00:00'
        ORDER BY s.sample_datetime, si.site_name, l.lab_name, lr.analyte;
        """,
    ),
    (
        "Q1b — Boggy Creek: lab rows (any year in DB; same filters otherwise) — first 80 rows",
        """
        SELECT
          s.sample_key,
          si.site_name,
          s.sample_datetime,
          l.lab_name,
          lr.analyte,
          lr.value,
          lr.unit
        FROM lab_results lr
        JOIN lab_submissions ls ON lr.lab_submission_id = ls.lab_submission_id
        JOIN labs l ON ls.lab_id = l.lab_id
        JOIN samples s ON ls.sample_id = s.sample_id
        JOIN sites si ON s.site_id = si.site_id
        WHERE si.watershed = 'Boggy Creek'
          AND s.sample_key LIKE 'boggy|%'
        ORDER BY s.sample_datetime, si.site_name, lr.analyte
        LIMIT 80;
        """,
    ),
    (
        "Q2 — Average calcium (ca_mgl, mg/L) by calendar year for one site in a watershed",
        """
        SELECT
          CAST(strftime('%Y', s.sample_datetime) AS INTEGER) AS year,
          ROUND(AVG(lr.value), 4) AS avg_ca_mgl,
          COUNT(*) AS n_measurements,
          MIN(lr.value) AS min_ca_mgl,
          MAX(lr.value) AS max_ca_mgl
        FROM lab_results lr
        JOIN lab_submissions ls ON lr.lab_submission_id = ls.lab_submission_id
        JOIN samples s ON ls.sample_id = s.sample_id
        JOIN sites si ON s.site_id = si.site_id
        WHERE si.watershed = 'Waller'
          AND si.site_name = 'DSP40'
          AND lr.analyte = 'ca_mgl'
          AND lr.unit = 'mg/L'
          AND lr.value IS NOT NULL
          AND s.sample_datetime IS NOT NULL
          AND s.sample_datetime != 'unknown'
          AND LENGTH(s.sample_datetime) >= 4
        GROUP BY 1
        HAVING year IS NOT NULL
        ORDER BY year;
        """,
    ),
    (
        "Q3 — Field + lab summary per sample (useful template): one watershed, recent samples",
        """
        SELECT
          s.sample_key,
          si.site_name,
          si.watershed,
          s.sample_datetime,
          fr.ph,
          fr.temperature_c,
          fr.conductivity_us,
          l.lab_name,
          COUNT(lr.lab_result_id) AS n_lab_result_rows
        FROM samples s
        JOIN sites si ON s.site_id = si.site_id
        LEFT JOIN field_results fr ON fr.sample_id = s.sample_id
        LEFT JOIN lab_submissions ls ON ls.sample_id = s.sample_id
        LEFT JOIN labs l ON l.lab_id = ls.lab_id
        LEFT JOIN lab_results lr ON lr.lab_submission_id = ls.lab_submission_id
        WHERE si.watershed = 'Boggy Creek'
        GROUP BY s.sample_id, ls.lab_submission_id
        ORDER BY s.sample_datetime DESC
        LIMIT 25;
        """,
    ),
    (
        "Q4 — Distinct labs and how many analyte rows they contributed (whole DB)",
        """
        SELECT
          l.lab_name,
          COUNT(lr.lab_result_id) AS n_lab_result_rows,
          COUNT(DISTINCT ls.sample_id) AS n_distinct_samples
        FROM labs l
        JOIN lab_submissions ls ON ls.lab_id = l.lab_id
        JOIN lab_results lr ON lr.lab_submission_id = ls.lab_submission_id
        GROUP BY l.lab_id
        ORDER BY n_lab_result_rows DESC
        LIMIT 20;
        """,
    ),
    (
        "Q5 — Views (if present): sample + field snapshot",
        """
        SELECT sample_id, site_name, watershed, sample_datetime, ph, temperature_c, conductivity_us
        FROM v_samples_full
        WHERE watershed = 'Boggy Creek'
        ORDER BY sample_datetime DESC
        LIMIT 15;
        """,
    ),
]


def _run(cur: sqlite3.Cursor, sql: str) -> tuple[list[str], list[tuple]]:
    cur.execute(sql)
    cols = [d[0] for d in cur.description] if cur.description else []
    rows = cur.fetchall()
    return cols, rows


def _md_cell(v: object) -> str:
    """Escape cell content for GFM pipe tables (pipes, newlines)."""
    if v is None:
        return ""
    s = str(v).replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    s = s.replace("|", "\\|")
    return s


def _fmt_md_table(cols: list[str], rows: list[tuple], max_rows: int = 500) -> str:
    if not cols:
        return "_No columns — empty result or non-SELECT._\n"
    header = "| " + " | ".join(_md_cell(c) for c in cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    if not rows:
        empty_cells = ["*No rows*"] + [""] * (len(cols) - 1)
        placeholder = "| " + " | ".join(empty_cells) + " |"
        return "\n".join([header, sep, placeholder]) + "\n\n_0 row(s) total._\n"
    body_lines: list[str] = []
    shown = 0
    for i, r in enumerate(rows):
        if shown >= max_rows:
            omit_msg = f"… ({len(rows) - max_rows} more rows omitted)"
            pad = [""] * (len(cols) - 1) if len(cols) > 1 else []
            body_lines.append("| " + " | ".join([omit_msg, *pad]) + " |")
            break
        body_lines.append("| " + " | ".join(_md_cell(v) for v in r) + " |")
        shown += 1
    tail = f"\n_{len(rows)} row(s) total._\n"
    return "\n".join([header, sep, *body_lines]) + tail


def main() -> None:
    lines: list[str] = []
    lines.append("# Template SQL queries — `combined_all.db`")
    lines.append("")
    lines.append(f"**Database:** `{DB}`")
    lines.append("")
    lines.append("## Interpretation and QA flags")
    lines.append("")
    lines.append(
        textwrap.dedent(
            """
            - **Q1 empty (2000–2002 Boggy):** Expected if the merged DB has no Boggy lab rows in that window; it is a *coverage* finding, not a broken query.
            - **Q4 — `Unknown Lab` dominates row counts:** Worth tracing in ETL (missing lab name in source vs. default placeholder). High volume suggests systematic fallback, not random gaps.
            - **Q3 — repeated rows for the same sample:** `GROUP BY s.sample_id, ls.lab_submission_id` still emits one row per *submission*; multiple submissions per sample look like duplicates. Tighten the template with `DISTINCT` / subqueries or aggregate at `sample_id` only if you want one row per sample.
            - **Many `sample_datetime = 'unknown'` (Q3, Q5):** Limits time-based analysis; consider improving date parsing in extractors or flagging completeness in reports.
            - **Negative analytes (e.g. trace metals in Q1b):** Often non-detect / imputed values from the source sheet; treat as *data semantics*, not necessarily SQL bugs.
            - **Q5 site names (e.g. `C 250`, `AC 500`):** Likely experimental/treatment labels in the Boggy workbook, not stream sites—confirm against the source workbook when mapping to geography.
            """
        ).strip()
    )
    lines.append("")
    lines.append("## Schema and query notes")
    lines.append("")
    lines.append(
        "- `sample_datetime` is stored as TEXT (ISO-like). Use string bounds, e.g. `>= '2000-01-01T00:00:00'`.\n"
        "- Boggy Creek rows from the Boggy extractor use `sample_key` with prefix `boggy` + `|` (pipe) and `sites.watershed = 'Boggy Creek'`.\n"
        "- Banner/Master-style dissolved calcium is often analyte `ca_mgl` with unit `mg/L`.\n"
        "- Christian Supp uses slug analytes (e.g. `ca_ppm_ug_g`); adjust `WHERE` if you need those sources."
    )
    lines.append("")

    conn = sqlite3.connect(str(DB))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    try:
        for idx, (title, sql) in enumerate(QUERIES, start=1):
            sql_clean = textwrap.dedent(sql).strip()
            lines.append(f"## {title}")
            lines.append("")
            lines.append("```sql")
            lines.append(sql_clean)
            lines.append("```")
            lines.append("")
            lines.append("### Results")
            lines.append("")
            try:
                cols, rows = _run(cur, sql_clean)
                lines.append(_fmt_md_table(cols, rows))
            except sqlite3.Error as e:
                lines.append(f"_Query error: `{e}`_\n")
            lines.append("")
    finally:
        conn.close()

    lines.append("---")
    lines.append("_End of report._")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
