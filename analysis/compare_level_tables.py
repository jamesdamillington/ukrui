"""Check a run's level tables against a reference copy, after a code change.

Written to check the two-step level table (level_codes, then
zone_level_table) against the one-step one it replaced (2026-12-22:
identical on London SE and England); kept for later changes. Before
rerunning, copy a zone set's tables aside, with the island-sets CSVs, which
sit beside the level codes:

    d=outputs/<run>/zones/<set>
    cp -r $d/level_table $d/level_table_reference
    cp data/derived/<run>/neighbourhood/layers/level_codes/*__island_sets.csv $d/level_table_reference/

then run snakemake and, from the project root:

    python analysis/compare_level_tables.py [--run london_se_rui_2022] [--zone-set lsoa]

For each composite it checks that the island-sets CSV is identical (if the
reference has one) and that the tables have the same columns, the same rows
(zone, kind and levels) and the same areas. Areas can differ in the last
bits when sums are taken in another order, so equality is to a relative
tolerance (1e-9). Writes <zone set dir>/compare_level_tables.csv and prints
it. Delete the reference folder once the check passes.

Memory: one composite's pair of tables at a time (London SE 1 GB peak,
5 s, mostly copies made while sorting; England a few times that).
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from ukrui.config import load_run_config

RELATIVE_TOLERANCE = 1e-9


def sorted_table(path):
    """Read a level table, sorted by every column but area (missing levels last)."""
    table = pd.read_parquet(path)
    keys = [c for c in table.columns if c != "area_ha"]
    return table.sort_values(keys, na_position="last", ignore_index=True), keys


def compare_composite(reference_dir, new_dir, sets_dir, composite):
    """One row of results for one composite."""
    row = {"composite": composite}
    sets_name = f"{composite}__island_sets.csv"
    # True if the reference has no island-sets CSV (nothing to compare).
    row["island_sets_identical"] = (
        not (reference_dir / sets_name).exists()
        or pd.read_csv(reference_dir / sets_name).equals(pd.read_csv(sets_dir / sets_name))
    )

    old, keys = sorted_table(reference_dir / f"{composite}.parquet")
    new, new_keys = sorted_table(new_dir / f"{composite}.parquet")
    row["rows_reference"] = len(old)
    row["rows_new"] = len(new)
    row["columns_identical"] = list(old.columns) == list(new.columns)
    row["dtypes_identical"] = row["columns_identical"] and old.dtypes.equals(new.dtypes)
    if not row["columns_identical"] or len(old) != len(new):
        row["rows_identical"] = False
    else:
        # Same keys in the same order (sorted above); DataFrame.equals treats
        # missing levels in the same places as equal.
        row["rows_identical"] = old[keys].equals(new[keys])

    if row["rows_identical"]:
        difference = (new["area_ha"] - old["area_ha"]).abs()
        relative = difference / old["area_ha"].abs().clip(lower=np.finfo(float).tiny)
        row["max_abs_diff_ha"] = difference.max()
        row["max_rel_diff"] = relative.max()
        row["areas_equal"] = bool(np.allclose(new["area_ha"], old["area_ha"],
                                              rtol=RELATIVE_TOLERANCE, atol=0))
    else:
        # Rows differ: count those present on one side only, to show where.
        merged = old[keys].merge(new[keys], how="outer", on=keys, indicator=True)
        row["rows_reference_only"] = int((merged["_merge"] == "left_only").sum())
        row["rows_new_only"] = int((merged["_merge"] == "right_only").sum())
        row["areas_equal"] = False
    row["total_area_reference_ha"] = old["area_ha"].sum()
    row["total_area_new_ha"] = new["area_ha"].sum()
    row["pass"] = all(row[k] for k in ("island_sets_identical", "columns_identical",
                                       "dtypes_identical", "rows_identical", "areas_equal"))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", default=None, help="run name in config/config.yml (default: its default run)")
    parser.add_argument("--config", type=Path, default=Path("config/config.yml"))
    parser.add_argument("--zone-set", default=None, help="zone set (default: the run's primary_zone_set)")
    args = parser.parse_args()

    cfg = load_run_config(args.config, args.run)
    zone_set = args.zone_set or cfg["primary_zone_set"]
    set_dir = Path(cfg["output_dir"]) / cfg["run_name"] / "zones" / zone_set
    reference_dir = set_dir / "level_table_reference"
    new_dir = set_dir / "level_table"
    sets_dir = Path(cfg["derived_dir"]) / cfg["run_name"] / "neighbourhood" / "layers" / "level_codes"
    composites = sorted(p.stem for p in reference_dir.glob("*.parquet"))
    if not composites:
        raise FileNotFoundError(f"No reference tables in {reference_dir}; copy level_table there first.")

    results = pd.DataFrame([compare_composite(reference_dir, new_dir, sets_dir, c) for c in composites])
    output = set_dir / "compare_level_tables.csv"
    results.to_csv(output, index=False)
    with pd.option_context("display.width", 200, "display.max_columns", None):
        print(results.T)
    print(f"\nAll pass: {bool(results['pass'].all())}. Written to {output}")


if __name__ == "__main__":
    main()
