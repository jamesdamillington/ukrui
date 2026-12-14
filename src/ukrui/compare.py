"""Compare pipeline outputs with a reference, e.g. Python outputs with R's.

Port of R/compare.R, plus matching of patch ids (arbitrary numbers, so
compared by the patches they pick out) and difference rasters for QGIS.
Functions take arrays and tables and return dicts, tables or arrays;
reading and writing are left to analysis/compare_outputs.py.
"""

import numpy as np
import pandas as pd

# Value of a difference raster where one output is NaN or Inf and the other
# is not, so such cells stand out from ordinary differences.
STATUS_MISMATCH = 1e6


def _capped(ref: np.ndarray, cap: float | None) -> np.ndarray:
    """ref with values beyond cap set to Inf, as a capped output codes them
    (R's surface distances are uncapped, Python's capped at
    max_surface_distance_m)."""
    if cap is None:
        return ref
    ref = ref.astype(np.float64, copy=True)
    ref[ref > cap] = np.inf
    return ref


def compare_band(new: np.ndarray, ref: np.ndarray, cap: float | None = None) -> dict:
    """Compare one band cell by cell, as R's compare_band().

    NaN and Inf are counted separately, since distance layers use Inf for
    barrier, unreachable and beyond-cap cells. max_abs_diff and n_diff are
    over cells finite in both; NaN or Inf disagreements show up in
    na_mismatch and inf_mismatch instead. Integer bands (masks with NoData
    255) have no NaN or Inf, so every difference is in n_diff.

    Args:
        cap: if given, reference values above it count as Inf.
    """
    if new.shape != ref.shape:
        raise ValueError(f"Bands differ in shape: {new.shape} and {ref.shape}")
    ref = _capped(ref, cap)
    new_f = new.astype(np.float64, copy=False)
    ref_f = ref.astype(np.float64, copy=False)
    new_nan, ref_nan = np.isnan(new_f), np.isnan(ref_f)
    new_inf, ref_inf = np.isinf(new_f), np.isinf(ref_f)
    both_finite = np.isfinite(new_f) & np.isfinite(ref_f)
    diff = np.abs(new_f[both_finite] - ref_f[both_finite])
    return {
        "na_new": int(new_nan.sum()),
        "na_ref": int(ref_nan.sum()),
        "na_mismatch": int((new_nan != ref_nan).sum()),
        "inf_new": int(new_inf.sum()),
        "inf_ref": int(ref_inf.sum()),
        "inf_mismatch": int((new_inf != ref_inf).sum()),
        "max_abs_diff": float(diff.max()) if diff.size else np.nan,
        "n_diff": int((diff > 0).sum()),
    }


def difference_layer(new: np.ndarray, ref: np.ndarray, cap: float | None = None) -> np.ndarray:
    """float32 new - ref where the two differ, NaN where they agree, and
    STATUS_MISMATCH where one is NaN or Inf and the other is not (or both
    Inf of opposite sign). Shown in QGIS, every visible cell is a
    disagreement."""
    ref = _capped(ref, cap)
    new_f = new.astype(np.float64, copy=False)
    ref_f = ref.astype(np.float64, copy=False)
    with np.errstate(invalid="ignore"):
        diff = new_f - ref_f
    same = (new_f == ref_f) | (np.isnan(new_f) & np.isnan(ref_f))
    out = np.where(same, np.nan, diff).astype(np.float32)
    out[~same & ~np.isfinite(diff)] = STATUS_MISMATCH
    return out


def match_patch_ids(new: np.ndarray, ref: np.ndarray) -> tuple[dict, pd.Series]:
    """Check two patch-id layers pick out the same patches.

    Ids are arbitrary (labelling order), so patches are compared by cells:
    the layers agree if they mark the same cells as patch cells and each
    reference id pairs with exactly one new id and vice versa.

    Returns:
        (measures, mapping): measures has n_new, n_ref (patch counts),
        same_cells and one_to_one; mapping is a Series from reference id to
        new id (meaningful only if one_to_one), for comparing per-patch
        tables such as labels.
    """
    if new.shape != ref.shape:
        raise ValueError(f"Layers differ in shape: {new.shape} and {ref.shape}")
    new_cells, ref_cells = new > 0, ref > 0
    same_cells = bool(np.array_equal(new_cells, ref_cells))
    both = new_cells & ref_cells
    # Unique (ref, new) pairs, as one int64 key per cell: ids fit in 32 bits.
    keys = np.unique((ref[both].astype(np.int64) << 32) | new[both].astype(np.int64))
    pairs = pd.DataFrame({"ref": keys >> 32, "new": keys & 0xFFFFFFFF})
    n_new = len(np.unique(new[new_cells]))
    n_ref = len(np.unique(ref[ref_cells]))
    one_to_one = same_cells and len(pairs) == n_new == n_ref and pairs["ref"].is_unique and pairs["new"].is_unique
    measures = {"n_new": n_new, "n_ref": n_ref, "same_cells": same_cells, "one_to_one": bool(one_to_one)}
    return measures, pairs.set_index("ref")["new"]


def threshold_flips(
    new: np.ndarray, ref: np.ndarray, thresholds: list[float], near: float = 0.01, cap: float | None = None
) -> pd.DataFrame:
    """Cells on different sides of each distance threshold, as R's
    threshold_flips(): one row per threshold with n_in_new, n_in_ref,
    n_flip, n_at_ref (reference cells within `near` m of it) and
    max_abs_diff_near (over cells finite in both and at most 1000 m in the
    reference). NaN cells are left out; Inf is never within reach."""
    ref = _capped(ref, cap)
    valid = ~np.isnan(new) & ~np.isnan(ref)
    close = valid & np.isfinite(new) & np.isfinite(ref) & (ref <= 1000)
    max_near = float(np.abs(new[close] - ref[close]).max()) if close.any() else np.nan
    rows = []
    for d in thresholds:
        in_new, in_ref = new[valid] <= d, ref[valid] <= d
        rows.append({
            "threshold": d,
            "n_in_new": int(in_new.sum()),
            "n_in_ref": int(in_ref.sum()),
            "n_flip": int((in_new != in_ref).sum()),
            "n_at_ref": int((np.abs(ref[valid] - d) <= near).sum()),
            "max_abs_diff_near": max_near,
        })
    return pd.DataFrame(rows)


def compare_tables(new: pd.DataFrame, ref: pd.DataFrame, key: list[str]) -> dict:
    """Compare two tables with rows matched on key columns (not position, as
    R's compare_tables() does: row order is not part of the Python port's
    contract).

    Returns rows_new, rows_ref, same_columns (names and order), same_keys,
    na_mismatch, max_abs_diff and max_rel_diff over numeric columns present
    in both (relative to the reference, for values not near zero).
    """
    same_columns = list(new.columns) == list(ref.columns)
    merged = ref.merge(new, on=key, how="outer", suffixes=("_ref", "_new"), indicator=True)
    same_keys = bool((merged["_merge"] == "both").all())
    merged = merged[merged["_merge"] == "both"]
    numeric = [c for c in ref.columns if c not in key and c in new.columns and pd.api.types.is_numeric_dtype(ref[c])]
    na_mismatch, abs_diffs, rel_diffs = 0, [], []
    for column in numeric:
        a, b = merged[f"{column}_ref"].astype(float), merged[f"{column}_new"].astype(float)
        na_mismatch += int((a.isna() != b.isna()).sum())
        diff = (b - a).abs()
        abs_diffs.append(diff.max())
        rel_diffs.append((diff / a.abs().where(a.abs() > 1e-12)).max())
    return {
        "rows_new": len(new),
        "rows_ref": len(ref),
        "same_columns": same_columns,
        "same_keys": same_keys,
        "na_mismatch": na_mismatch,
        "max_abs_diff": float(np.nanmax(abs_diffs)) if abs_diffs else np.nan,
        "max_rel_diff": float(np.nanmax(rel_diffs)) if rel_diffs else np.nan,
    }
