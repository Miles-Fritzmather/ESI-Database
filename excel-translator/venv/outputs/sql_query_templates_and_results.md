# Template SQL queries — `combined_all.db`

**Database:** `/Users/miles/Code_Projects/Work/ESRI/excel-translator/venv/outputs/combined_all.db`

## Interpretation and QA flags

- **Q1 empty (2000–2002 Boggy):** Expected if the merged DB has no Boggy lab rows in that window; it is a *coverage* finding, not a broken query.
- **Q4 — `Unknown Lab` dominates row counts:** Worth tracing in ETL (missing lab name in source vs. default placeholder). High volume suggests systematic fallback, not random gaps.
- **Q3 — repeated rows for the same sample:** `GROUP BY s.sample_id, ls.lab_submission_id` still emits one row per *submission*; multiple submissions per sample look like duplicates. Tighten the template with `DISTINCT` / subqueries or aggregate at `sample_id` only if you want one row per sample.
- **Many `sample_datetime = 'unknown'` (Q3, Q5):** Limits time-based analysis; consider improving date parsing in extractors or flagging completeness in reports.
- **Negative analytes (e.g. trace metals in Q1b):** Often non-detect / imputed values from the source sheet; treat as *data semantics*, not necessarily SQL bugs.
- **Q5 site names (e.g. `C 250`, `AC 500`):** Likely experimental/treatment labels in the Boggy workbook, not stream sites—confirm against the source workbook when mapping to geography.

## Schema and query notes

- `sample_datetime` is stored as TEXT (ISO-like). Use string bounds, e.g. `>= '2000-01-01T00:00:00'`.
- Boggy Creek rows from the Boggy extractor use `sample_key` with prefix `boggy` + `|` (pipe) and `sites.watershed = 'Boggy Creek'`.
- Banner/Master-style dissolved calcium is often analyte `ca_mgl` with unit `mg/L`.
- Christian Supp uses slug analytes (e.g. `ca_ppm_ug_g`); adjust `WHERE` if you need those sources.

## Q1 — Boggy Creek: all lab-measured rows (2000–2002 inclusive)

```sql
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
```

### Results

| sample_key | site_name | sample_datetime | lab_name | analyte | value | unit | report_reference |
| --- | --- | --- | --- | --- | --- | --- | --- |
| *No rows* |  |  |  |  |  |  |  |

_0 row(s) total._


## Q1b — Boggy Creek: lab rows (any year in DB; same filters otherwise) — first 80 rows

```sql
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
```

### Results

| sample_key | site_name | sample_datetime | lab_name | analyte | value | unit |
| --- | --- | --- | --- | --- | --- | --- |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | al_ppb | 35.72 | ppb |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | as_ppb | 1.44 | ppb |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | b_ppb | 56.06 | ppb |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | bicarbonate_mgl | 133.59 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | br_ppm | 0.07 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | ca_hco3_sum | 176.66 | meq/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | ca_meq | 2.149201596806387 | mEq/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | ca_mg_ratio | 14.75 | ratio |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | ca_ppm | 43.07 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | ca_rel | 0.40299760682425795 | % |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | charge_balance_pct | -5.150799483414234 | % |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | cl_meq | 1.4471086036671366 | mEq/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | cl_ppm | 51.3 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | cl_rel | 0.3525185831372132 | % |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | cu_ppb | 4.53 | ppb |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | f_ppm | 0.25 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | fe_ppb | 39.29 | ppb |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | hco3_meq | 2.1892822025565386 | mEq/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | hco3_rel | 0.5333135731326692 | % |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | k_ppm | 3.05 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | li_ppb | 3.06 | ppb |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | mg_meq | 0.24032921810699587 | mEq/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | mg_ppm | 2.92 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | mg_rel | 0.045064222868148866 | % |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | mn_ppb | 13.19 | ppb |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | na_ppm | 32.81 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | na_so4_cl_sum | 106.62 | meq/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | nak_meq | 2.943507298495628 | mEq/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | nak_rel | 0.5519381703075932 | % |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | ni_ppb | 1.65 | ppb |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | no2_ppm | 0.0 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | no3_ppm | 5.1 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | p_ppb | 121.73 | ppb |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | pct_ecoli_of_total_coliform | 6.988285532921693 | % |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | po4_ppm | 3.73 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | si_ppm | 2.48 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | so4_meq | 0.46866541744742873 | mEq/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | so4_ppm | 22.51 | mg/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | so4_rel | 0.11416784373011746 | % |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | sr_ca_ratio | 3.5537497097747854 | ratio |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | sr_mg_ratio | 52.417808219178085 | ratio |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | sr_ppb | 153.06 | ppb |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | total_anions_meq | 4.105056223671104 | mEq/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | total_cations_meq | 5.333038113409011 | mEq/L |
| boggy\|Upstream Pipe\|2022-03-07T00:00:00\|5 | Upstream Pipe | 2022-03-07T00:00:00 | Boggy Creek Field/Lab | zn_ppb | 3.42 | ppb |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | al_ppb | -1.904 | ppb |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | as_ppb | 0.85 | ppb |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | b_ppb | 82.81 | ppb |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | bicarbonate_mgl | 393.084 | mg/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | br_ppm | 0.3182572231814791 | mg/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | ca_hco3_sum | 518.681 | meq/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | ca_meq | 6.267315369261477 | mEq/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | ca_mg_ratio | 21.63276132603727 | ratio |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | ca_ppm | 125.597 | mg/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | ca_rel | 0.6252391623426091 | % |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | charge_balance_pct | -4.6332251254884795 | % |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | cl_meq | 1.3209981562703739 | mEq/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | cl_ppm | 46.829384639784756 | mg/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | cl_rel | 0.15425201296717167 | % |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | cu_ppb | 0.55 | ppb |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | f_ppm | 0.4 | mg/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | fe_ppb | 0.0271 | ppb |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | hco3_meq | 6.44188790560472 | mEq/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | hco3_rel | 0.7522146583110192 | % |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | k_ppm | 1.44097 | mg/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | li_ppb | 3.39 | ppb |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | mg_meq | 0.4778493827160493 | mEq/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | mg_ppm | 5.80587 | mg/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | mg_rel | 0.04767115266620479 | % |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | mn_ppb | 1.76 | ppb |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | na_ppm | 37.11919 | mg/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | na_so4_cl_sum | 122.42106933514461 | meq/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | nak_meq | 3.2787041077072563 | mEq/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | nak_rel | 0.3270896849911862 | % |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | ni_ppb | 2.42 | ppb |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | no2_ppm | 0.0 | mg/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | no3_ppm | 15.726505980958256 | mg/L |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | p_ppb | 2.499 | ppb |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | pct_ecoli_of_total_coliform | 55.785203785976435 | % |
| boggy\|East Branch Headwaters\|2024-02-16T00:00:00\|1 | East Branch Headwaters | 2024-02-16T00:00:00 | Boggy Creek Field/Lab | po4_ppm | 11.701064465576598 | mg/L |
_80 row(s) total._


## Q2 — Average calcium (ca_mgl, mg/L) by calendar year for one site in a watershed

```sql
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
```

### Results

| year | avg_ca_mgl | n_measurements | min_ca_mgl | max_ca_mgl |
| --- | --- | --- | --- | --- |
| 2018 | 108.4134 | 6 | 94.63434983681096 | 122.19240687414866 |
| 2019 | 113.6909 | 3 | 113.69092806308015 | 113.69092806308015 |
| 2020 | 73.2619 | 39 | 34.58672945933416 | 101.90861578881707 |
| 2021 | 124.3998 | 3 | 124.39980276679843 | 124.39980276679843 |
| 2022 | 117.0791 | 9 | 104.09827114624505 | 123.777 |
| 2023 | 116.3125 | 12 | 94.7 | 136.85 |
_6 row(s) total._


## Q3 — Field + lab summary per sample (useful template): one watershed, recent samples

```sql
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
```

### Results

| sample_key | site_name | watershed | sample_datetime | ph | temperature_c | conductivity_us | lab_name | n_lab_result_rows |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| boggy\|Downstream Pipe\|unknown\|6 | Downstream Pipe | Boggy Creek | unknown | 7.62 | 24.1 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Downstream Pipe\|unknown\|6 | Downstream Pipe | Boggy Creek | unknown | 7.62 | 24.1 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Greenbelt Rosewood\|unknown\|7 | Greenbelt Rosewood | Boggy Creek | unknown | 8.2 | 15.9 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Greenbelt Rosewood\|unknown\|7 | Greenbelt Rosewood | Boggy Creek | unknown | 8.2 | 15.9 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Govalle Park TF\|unknown\|8 | Govalle Park TF | Boggy Creek | unknown | 5.85 | 12.5 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Vineland\|unknown\|2 | Vineland | Boggy Creek | unknown | 8.16 | 14.7 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Vineland\|unknown\|2 | Vineland | Boggy Creek | unknown | 8.16 | 14.7 |  | Boggy Creek Field/Lab | 42 |
| boggy\|West Branch Headwaters\|unknown\|3 | West Branch Headwaters | Boggy Creek | unknown | 8.95 | 18.9 |  | Boggy Creek Field/Lab | 45 |
| boggy\|West Branch Headwaters\|unknown\|3 | West Branch Headwaters | Boggy Creek | unknown | 8.95 | 18.9 |  | Boggy Creek Field/Lab | 44 |
| boggy\|Cherrywood Pocket Park\|unknown\|4 | Cherrywood Pocket Park | Boggy Creek | unknown | 8.0 | 17.2 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Cherrywood Pocket Park\|unknown\|4 | Cherrywood Pocket Park | Boggy Creek | unknown | 8.0 | 17.2 |  | Boggy Creek Field/Lab | 38 |
| boggy\|Govalle Park\|unknown\|8 | Govalle Park | Boggy Creek | unknown | 9.08 | 16.6 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Govalle Park\|unknown\|8 | Govalle Park | Boggy Creek | unknown | 9.08 | 16.6 |  | Boggy Creek Field/Lab | 43 |
| boggy\|Upstream Pipe\|unknown\|5 | Upstream Pipe | Boggy Creek | unknown | 8.02 | 15.8 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Upstream Pipe\|unknown\|5 | Upstream Pipe | Boggy Creek | unknown | 8.02 | 15.8 |  | Boggy Creek Field/Lab | 38 |
| boggy\|Tannehill Branch\|unknown\|9 | Tannehill Branch | Boggy Creek | unknown | 7.79 | 14.0 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Tannehill Branch\|unknown\|9 | Tannehill Branch | Boggy Creek | unknown | 7.79 | 14.0 |  | Boggy Creek Field/Lab | 43 |
| boggy\|Fort Branch\|unknown\|10 | Fort Branch | Boggy Creek | unknown | 7.94 | 13.4 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Fort Branch\|unknown\|10 | Fort Branch | Boggy Creek | unknown | 7.94 | 13.4 |  | Boggy Creek Field/Lab | 38 |
| boggy\|183 Trail Hwy\|unknown\|11 | 183 Trail Hwy | Boggy Creek | unknown | 7.85 | 14.7 |  | Boggy Creek Field/Lab | 45 |
| boggy\|183 Trail Hwy\|unknown\|11 | 183 Trail Hwy | Boggy Creek | unknown | 7.85 | 14.7 |  | Boggy Creek Field/Lab | 44 |
| boggy\|East Branch Headwaters\|unknown\|1 | East Branch Headwaters | Boggy Creek | unknown | 7.68 | 21.2 |  | Boggy Creek Field/Lab | 45 |
| boggy\|East Branch Headwaters\|unknown\|1 | East Branch Headwaters | Boggy Creek | unknown | 7.68 | 21.2 |  | Boggy Creek Field/Lab | 43 |
| boggy\|Springdale Parking Garage\|unknown\|* | Springdale Parking Garage | Boggy Creek | unknown | 8.38 | 27.8 |  | Boggy Creek Field/Lab | 45 |
| boggy\|Tannehill Spring\|unknown\|na | Tannehill Spring | Boggy Creek | unknown | 7.57 | 19.4 |  | Boggy Creek Field/Lab | 44 |
_25 row(s) total._


## Q4 — Distinct labs and how many analyte rows they contributed (whole DB)

```sql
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
```

### Results

| lab_name | n_lab_result_rows | n_distinct_samples |
| --- | --- | --- |
| Unknown Lab | 29723 | 1599 |
| ICP-Q-MS (UT DGS) | 29155 | 1277 |
| UT ICPMS | 17393 | 547 |
| UMN ICPMS | 9140 | 305 |
| Dionex ICS (UMN) | 3687 | 255 |
| IC (UT CAEE) | 3391 | 273 |
| LCRA | 2634 | 81 |
| HPLC (UT DGS) | 2337 | 159 |
| Boggy Creek Field/Lab | 2308 | 39 |
| UT DGS Titration | 1242 | 414 |
| ICP-MS | 470 | 28 |
| ICPMS | 462 | 11 |
_12 row(s) total._


## Q5 — Views (if present): sample + field snapshot

```sql
SELECT sample_id, site_name, watershed, sample_datetime, ph, temperature_c, conductivity_us
FROM v_samples_full
WHERE watershed = 'Boggy Creek'
ORDER BY sample_datetime DESC
LIMIT 15;
```

### Results

| sample_id | site_name | watershed | sample_datetime | ph | temperature_c | conductivity_us |
| --- | --- | --- | --- | --- | --- | --- |
| 765 | AC 500 | Boggy Creek | unknown | 7.57 | 27.8 |  |
| 764 | AC 250 | Boggy Creek | unknown | 8.05 | 29.6 |  |
| 763 | C 1000 | Boggy Creek | unknown | 9.7 | 33.3 |  |
| 762 | C 750 | Boggy Creek | unknown | 10.04 | 34.3 |  |
| 761 | C 500 | Boggy Creek | unknown | 10.05 | 36.9 |  |
| 760 | C 250 | Boggy Creek | unknown | 9.51 | 35.3 |  |
| 759 | C 0 | Boggy Creek | unknown | 9.85 | 38.0 |  |
| 758 | BC 250 | Boggy Creek | unknown | 7.96 | 29.0 |  |
| 749 | East Univ Apartment | Boggy Creek | unknown | 9.49 | 22.5 |  |
| 748 | Govalle Fountain | Boggy Creek | unknown | 9.33 | 18.1 |  |
| 747 | Govalle C1 | Boggy Creek | unknown | 8.75 | 22.8 |  |
| 746 | Govalle C0 | Boggy Creek | unknown | 8.34 | 16.2 |  |
| 744 | Tannehill Spring | Boggy Creek | unknown | 7.57 | 19.4 |  |
| 743 | Springdale Parking Garage | Boggy Creek | unknown | 8.38 | 27.8 |  |
| 742 | East Branch Headwaters | Boggy Creek | unknown | 7.68 | 21.2 |  |
_15 row(s) total._


---
_End of report._