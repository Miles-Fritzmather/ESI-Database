"""Charge-balance and numeric alignment tests across full DB, clones, and single-table fragments."""

from __future__ import annotations

import math
import sqlite3

import pytest

from .charge_balance_lib import (
    compare_stored_vs_computed,
    fetch_submission_sample_keys,
    global_meq_totals,
    summarize_submissions,
)
from .db_fragment import (
    SCHEMA_TABLES,
    clone_full_database,
    single_table_fragment,
    subset_fragment,
    sum_lab_result_values,
    table_rowcount,
)


@pytest.mark.combined_db
def test_full_database_clone_rowcounts_match(combined_db_path):
    main = sqlite3.connect(str(combined_db_path))
    clone = clone_full_database(combined_db_path)
    try:
        for t in SCHEMA_TABLES:
            assert table_rowcount(main, t) == table_rowcount(clone, t)
    finally:
        main.close()
        clone.close()


@pytest.mark.combined_db
def test_full_database_clone_lab_value_sum_matches(combined_db_path):
    main = sqlite3.connect(str(combined_db_path))
    clone = clone_full_database(combined_db_path)
    try:
        assert sum_lab_result_values(main) == sum_lab_result_values(clone)
    finally:
        main.close()
        clone.close()


@pytest.mark.combined_db
def test_each_table_fragment_rowcounts_match(combined_db_path):
    main = sqlite3.connect(str(combined_db_path))
    try:
        for t in SCHEMA_TABLES:
            frag = single_table_fragment(combined_db_path, t)
            try:
                assert table_rowcount(main, t) == table_rowcount(frag, t)
            finally:
                frag.close()
    finally:
        main.close()


@pytest.mark.combined_db
def test_lab_results_fragment_value_sum_matches_whole_db(combined_db_path):
    main = sqlite3.connect(str(combined_db_path))
    frag = single_table_fragment(combined_db_path, "lab_results")
    try:
        assert sum_lab_result_values(main) == sum_lab_result_values(frag)
    finally:
        main.close()
        frag.close()


@pytest.mark.combined_db
def test_global_meq_totals_match_full_vs_clone(combined_db_path):
    main = sqlite3.connect(str(combined_db_path))
    clone = clone_full_database(combined_db_path)
    try:
        assert global_meq_totals(main) == global_meq_totals(clone)
        c, a = global_meq_totals(main)
        assert math.isfinite(c) and math.isfinite(a)
        assert c >= 0 and a >= 0
    finally:
        main.close()
        clone.close()


@pytest.mark.combined_db
def test_submission_charge_balance_vs_stored_when_ions_present(combined_db_path):
    """MASTER/Banner only: recompute CB from major ions (meq > mmol > mg/L precedence) vs stored CB."""
    main = sqlite3.connect(str(combined_db_path))
    try:
        subs = summarize_submissions(main)
        keys = fetch_submission_sample_keys(main)
        n_stored, n_scope, n_eval, n_pass, fails = compare_stored_vs_computed(
            subs,
            submission_sample_key=keys,
            allowed_sample_key_prefixes=("master|", "banner_hs_xlsx|", "banner_hs_v1|"),
            min_each_side_meq=0.05,
            max_abs_stored_cb=120.0,
            abs_tol=3.5,
        )
        assert n_stored > 0, "Expected stored charge_balance_pct rows in combined DB"
        assert n_scope > 80, f"Too few stored CB rows in MASTER/Banner scope (got {n_scope})"
        assert n_eval > 40, f"Too few high-quality ion panels for CB check (got {n_eval})"
        fail_rate = (n_eval - n_pass) / max(n_eval, 1)
        assert fail_rate <= 0.10, f"Too many CB mismatches ({n_eval - n_pass}/{n_eval}): {fails[:20]}"
    finally:
        main.close()


@pytest.mark.combined_db
def test_global_meq_totals_match_subset_join_fragment(combined_db_path):
    """Ion rollups use lab_results + lab_submissions; a two-table fragment must match the full database."""
    main = sqlite3.connect(str(combined_db_path))
    frag = subset_fragment(combined_db_path, "lab_submissions", "lab_results")
    try:
        c1, a1 = global_meq_totals(main)
        c2, a2 = global_meq_totals(frag)
        assert (c1, a1) == (c2, a2)
    finally:
        main.close()
        frag.close()
