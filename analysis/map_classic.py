"""Map candidate classic interface on settlement cells, for QGIS.

Exploratory. Run after snakemake and analysis/map_edge_ratio.py (the
default intermix rule needs the 500 m edge ratio), from the project root:

    python analysis/map_classic.py [--run london_se_rui_2022] [--reach-m 100]

The test is in src/ukrui/classic.py: settlement within surface reach d of a
vegetation patch of at least L ha, L = any patch (surface_distance_vegetation)
or config large_patch_ha. Isolated and intermix settlement (default rules)
come first in the label order and are shown separately; islands are not yet
taken out. Composites are those with edge ratio layers (as for intermix).

Writes to <derived_dir>/<run>/exploration/:
    classic__<composite>__d<reach>m.tif   settlement cells: 1 vegetation
        within d but no patch of 50 ha (classic only with no minimum); 2 a
        patch of at least 50 ha within d; 3 at least 100 ha; 4 at least
        500 ha; 5 isolated; 6 intermix. 0 = other cells (out of reach, not
        settlement). Codes 2-4 follow large_patch_ha.
and <output_dir>/<run>/classic_sweep.csv: classic area (ha) after isolated
and intermix are taken out, per composite, d and minimum patch size.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from map_intermix import SETTLEMENT, default_isolated
from ukrui.classic import classic_levels, large_patch_layer_name
from ukrui.config import load_run_config
from ukrui.intermix import intermix_levels
from ukrui.io import check_same_grid, copy_style, read_bands, write_bands
from ukrui.outputs import git_commit, provenance_tags

COMPOSITES = ["veg_no_arable", "veg_all"]


def default_intermix(settlement, distance, share, ratio, reach_m, intermix):
    """Settlement cells that are intermix under the default rule."""
    default = intermix["default"]
    level = intermix_levels(settlement, distance, share, ratio, reach_m, default["share_min"], intermix["ratio_min"])
    return level >= 3 + intermix["ratio_min"].index(default["ratio_min"])  # see intermix_levels()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    parser.add_argument("--reach-m", type=float, default=100, help="reach d for the maps (the table sweeps all)")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    neighbourhood = cfg["neighbourhood"]
    intermix = neighbourhood["intermix"]
    large_ha = neighbourhood["large_patch_ha"]
    min_has = [0, *large_ha]  # 0 = any patch
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    layers, exploration = run_dir / "neighbourhood", run_dir / "exploration"
    tags = provenance_tags(cfg["run_name"], git_commit("."))

    bands, grid = read_bands(layers / "settlement_masks.vrt", [SETTLEMENT])
    settlement = bands[SETTLEMENT]
    cell_ha = grid.transform.a**2 / 10_000
    isolated = default_isolated(layers, neighbourhood)
    radius = f"r{intermix['default']['radius_m']:g}m"

    rows = []
    for composite in COMPOSITES:
        any_distance = read_bands(layers / "surface_distance_vegetation.vrt", [composite])[0][composite]
        names = [f"{composite}__{large_patch_layer_name(ha)}" for ha in large_ha]
        large, large_grid = read_bands(layers / "surface_distance_large_patch.vrt", names)
        check_same_grid(grid, large_grid)
        distances = [any_distance, *(large[name] for name in names)]

        share = read_bands(layers / "focal_share.vrt", [f"{composite}__{radius}"])[0][f"{composite}__{radius}"]
        ratio_path = exploration / f"edge_ratio__{SETTLEMENT}__{composite}__{radius}.tif"
        ratio = next(iter(read_bands(ratio_path)[0].values()))

        for reach_m in neighbourhood["reach_distance_m"]:
            level = classic_levels(settlement, distances, min_has, reach_m)
            # Label order: isolated, then intermix, then classic. Intermix
            # uses the same d as classic (its reach condition).
            is_intermix = default_intermix(settlement, any_distance, share, ratio, reach_m, intermix) & ~isolated
            taken = (isolated | is_intermix) & (level > 0)
            classic = np.where(taken, 0, level)
            counts = np.bincount(classic.ravel(), minlength=len(min_has) + 1)
            for index, min_ha in enumerate(min_has):
                rows.append({
                    "composite": composite, "reach_m": reach_m, "min_patch_ha": min_ha,
                    "classic_ha": round(counts[index + 1:].sum() * cell_ha),
                    "isolated_ha": round((isolated & (level > 0)).sum() * cell_ha),
                    "intermix_ha": round((is_intermix & (level > 0)).sum() * cell_ha),
                })
            if reach_m == args.reach_m:
                coded = np.select([isolated & (level > 0), is_intermix & (level > 0)], [5, 6], classic.astype(np.int64))
                path = write_bands(
                    exploration / f"classic__{composite}__d{reach_m:g}m.tif",
                    {f"classic__{composite}": coded.astype(np.uint8)}, grid, "uint8", 0, tags,
                )
                copy_style(Path(cfg["python"]["style_dir"]) / "classic.qml", path)
                areas = np.bincount(coded.ravel(), minlength=7)[1:] * cell_ha
                print(f"Wrote {path}: ha in codes 1-6 = {areas.round().astype(int).tolist()}")

    table = pd.DataFrame(rows)
    table_path = Path(cfg["output_dir"]) / cfg["run_name"] / "classic_sweep.csv"
    table.to_csv(table_path, index=False)
    print(f"Wrote {table_path}\n")
    print(table.pivot_table(index=["composite", "reach_m"], columns="min_patch_ha", values="classic_ha").to_string())


if __name__ == "__main__":
    main()
