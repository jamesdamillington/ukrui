"""Tests for src/ukrui/compare.py, on small arrays and tables."""

import numpy as np
import pandas as pd
import pytest

from ukrui.compare import (
    STATUS_MISMATCH, compare_band, compare_tables, difference_layer, match_patch_ids, threshold_flips,
)

INF, NAN = np.inf, np.nan


def test_compare_band_counts_nan_inf_and_value_differences_separately():
    ref = np.array([[0.0, 25.0, INF], [NAN, 50.0, 100.0]], dtype=np.float32)
    new = np.array([[0.0, 25.5, 75.0], [NAN, NAN, 100.0]], dtype=np.float32)

    result = compare_band(new, ref)

    assert result == {"na_new": 2, "na_ref": 1, "na_mismatch": 1, "inf_new": 0, "inf_ref": 1,
                      "inf_mismatch": 1, "max_abs_diff": 0.5, "n_diff": 1}


def test_compare_band_treats_reference_beyond_the_cap_as_inf():
    ref = np.array([[100.0, 3000.0]])  # R: uncapped
    new = np.array([[100.0, INF]])     # Python: capped at 2500 m

    assert compare_band(new, ref)["inf_mismatch"] == 1
    assert compare_band(new, ref, cap=2500)["inf_mismatch"] == 0


def test_compare_band_handles_integer_masks():
    ref = np.array([[1, 0, 255]], dtype=np.uint8)
    new = np.array([[1, 1, 255]], dtype=np.uint8)

    result = compare_band(new, ref)

    assert (result["n_diff"], result["max_abs_diff"], result["na_mismatch"]) == (1, 1.0, 0)


def test_difference_layer_is_nan_where_outputs_agree():
    ref = np.array([[1.0, 2.0, INF, NAN, 5.0]])
    new = np.array([[1.0, 2.5, INF, NAN, INF]])

    diff = difference_layer(new, ref)

    assert diff.dtype == np.float32
    np.testing.assert_array_equal(diff, [[NAN, 0.5, NAN, NAN, STATUS_MISMATCH]])


def test_match_patch_ids_pairs_patches_by_cells_not_numbers():
    ref = np.array([[1, 1, 0], [0, 2, 2]], dtype=np.uint32)
    new = np.array([[7, 7, 0], [0, 3, 3]], dtype=np.uint32)  # same patches, other ids

    measures, mapping = match_patch_ids(new, ref)

    assert measures == {"n_new": 2, "n_ref": 2, "same_cells": True, "one_to_one": True}
    assert mapping.to_dict() == {1: 7, 2: 3}


def test_match_patch_ids_detects_split_and_moved_patches():
    ref = np.array([[1, 1, 0], [0, 2, 2]], dtype=np.uint32)
    split = np.array([[1, 4, 0], [0, 2, 2]], dtype=np.uint32)
    moved = np.array([[1, 1, 1], [0, 2, 0]], dtype=np.uint32)

    assert not match_patch_ids(split, ref)[0]["one_to_one"]
    assert not match_patch_ids(moved, ref)[0]["same_cells"]


def test_threshold_flips_counts_cells_changing_side():
    ref = np.array([75.0, 99.995, 100.0, 125.0, INF, NAN])
    new = np.array([75.0, 100.004, 100.0, 125.0, INF, 1.0])

    flips = threshold_flips(new, ref, [100])

    row = flips.iloc[0]
    assert (row.n_in_ref, row.n_in_new, row.n_flip, row.n_at_ref) == (3, 2, 1, 2)
    assert row.max_abs_diff_near == pytest.approx(0.009)


def test_compare_tables_matches_rows_by_key_and_reports_relative_differences():
    ref = pd.DataFrame({"id": ["a", "b"], "x": [1.0, 2.0], "y": [NAN, 4.0]})
    new = pd.DataFrame({"id": ["b", "a"], "x": [2.0, 1.000001], "y": [4.0, NAN]})  # reordered

    result = compare_tables(new, ref, ["id"])

    assert result["same_columns"] and result["same_keys"]
    assert result["na_mismatch"] == 0
    assert result["max_rel_diff"] == pytest.approx(1e-6)
    assert not compare_tables(new.iloc[:1], ref, ["id"])["same_keys"]
    assert not compare_tables(new[["id", "y", "x"]], ref, ["id"])["same_columns"]
