"""Candidate rules for road-side ribbons, laid out for checking in QGIS.

Where LCM maps a major road wider than the OS road footprint, strips of
built land survive beside it and become small false settlements (wiki:
RUI definition/Major roads, "Ribbons beside the road"). This script applies
a few candidate rules, each stated as a corridor width so it can be pictured
on the map, to the settlements touching the road footprint that
roads_diagnostic.py wrote (patches_<rule>_<min>ha.fgb), and writes:

    ribbon_candidates_<min>ha.fgb  every patch at least one rule relabels,
                                   with a 0/1 column per rule and n_rules
                                   (style by n_rules: high = all rules agree)
    ribbon_disagree_<min>ha.fgb    patches only some rules relabel: the
                                   borderline cases where the choice
                                   matters, largest first. In QGIS: open
                                   the attribute table, select a row, zoom.
    ribbon_rules_<min>ha.csv       patches and hectares each rule relabels

The rules are placeholders to compare, not decisions. Distances are from the
road centreline (to about 12.5 m), so with a 25 m footprint half width a
ribbon lies 25-75 m out.

From the project root, in the ukrui env, after roads_diagnostic.py:

    python analysis/roads_ribbons.py [--run london_se_rui_2022]
        [--folder hw25m] [--patches patches_closing_50m_0.4ha.fgb]
"""

import argparse
from pathlib import Path

import ukrui  # noqa: F401  (sets PROJ_DATA before pyogrio is used)

import geopandas as gpd
import pandas as pd

from ukrui.config import load_run_config

# Strict to loose. Each is a function of a patch's attributes.
RULES = {
    "within50_90": lambda p: p["share_within_50m"] >= 0.9,
    "within75_90": lambda p: p["share_within_75m"] >= 0.9,
    "within75_80_elong3": lambda p: (p["share_within_75m"] >= 0.8) & (p["elongation"] >= 3),
    "within100_90": lambda p: p["share_within_100m"] >= 0.9,
}

RULE_TEXT = {
    "within50_90": "90% or more of the patch within 50 m of a road centreline",
    "within75_90": "90% or more within 75 m",
    "within75_80_elong3": "80% or more within 75 m, and elongation 3 or more",
    "within100_90": "90% or more within 100 m",
}


def apply_rules(patches: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Add a 0/1 column per rule and n_rules (how many rules relabel it)."""
    out = patches.copy()
    for name, rule in RULES.items():
        out[name] = rule(out).astype(int)
    out["n_rules"] = out[list(RULES)].sum(axis=1)
    return out


def rule_summary(flagged: gpd.GeoDataFrame) -> pd.DataFrame:
    """Patches and hectares each rule relabels."""
    rows = [{"rule": name, "meaning": RULE_TEXT[name], "patches": int(flagged[name].sum()),
             "area_ha": round(float(flagged.loc[flagged[name] == 1, "area_ha"].sum()), 1)}
            for name in RULES]
    return pd.DataFrame(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", default=None)
    parser.add_argument("--folder", default="hw25m")
    parser.add_argument("--patches", default="patches_closing_50m_0.4ha.fgb")
    args = parser.parse_args(argv)

    cfg = load_run_config(run=args.run)
    folder = Path(cfg["derived_dir"]) / cfg["run_name"] / "roads_diagnostic" / args.folder
    size = args.patches.rsplit("_", 1)[-1].removesuffix(".fgb")  # e.g. "0.4ha"

    flagged = apply_rules(gpd.read_file(folder / args.patches))
    candidates = flagged[flagged["n_rules"] > 0]
    disagree = candidates[candidates["n_rules"] < len(RULES)].sort_values("area_ha", ascending=False)
    summary = rule_summary(flagged)

    candidates.to_file(folder / f"ribbon_candidates_{size}.fgb", driver="FlatGeobuf")
    disagree.to_file(folder / f"ribbon_disagree_{size}.fgb", driver="FlatGeobuf")
    summary.to_csv(folder / f"ribbon_rules_{size}.csv", index=False)

    print(f"{len(flagged):,} patches touch the footprint; {len(candidates):,} relabelled by at least one rule, "
          f"{(candidates['n_rules'] == len(RULES)).sum():,} by all, {len(disagree):,} by only some\n")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
