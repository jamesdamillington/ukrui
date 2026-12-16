"""Map candidate intermix definitions on settlement cells, for QGIS.

Exploratory. Run after snakemake and analysis/map_edge_ratio.py, from the
project root:

    python analysis/map_intermix.py [--run london_se_rui_2022]

The definition is in src/ukrui/intermix.py. Maps fix reach d at 100 m and
show every edge ratio threshold at once, with one map per vegetation share:
50% at every radius, 60% and 67% at 500 m only (a straight clean edge has
about 50%, so a higher minimum should leave more of it to classic). The
table sweeps all combinations. Island and isolated are not yet taken out.

Writes to <derived_dir>/<run>/exploration/:
    intermix__<composite>__r<radius>m[__share<percent>].tif (no suffix =
        50%)   1 share below the minimum; 2 ratio below 1.5; 3 ratio 1.5-2;
        4 ratio 2-3; 5 ratio 3 or more. The same cells are shown on every
        map of a composite.
and <output_dir>/<run>/intermix_sweep.csv: intermix area per combination, in
all settlements ("all") and by settlement size.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from map_edge_ratio import SIZE_LABELS, settlement_size_class
from ukrui.config import load_run_config
from ukrui.intermix import intermix_levels
from ukrui.io import check_same_grid, copy_style, read_bands, write_bands
from ukrui.outputs import git_commit, provenance_tags

COMPOSITES = ["veg_no_arable", "veg_all"]
SETTLEMENT = "settlement_0.4ha"
REACH_M = 100
SHARES = [0.3, 0.4, 0.5, 0.6, 0.67]
MAP_SHARES = {100: [0.5], 250: [0.5], 500: [0.5, 0.6, 0.67]}  # by radius in m
RATIOS = [1.5, 2, 3]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    layers, exploration = run_dir / "neighbourhood", run_dir / "exploration"
    tags = provenance_tags(cfg["run_name"], git_commit("."))
    bands, grid = read_bands(layers / "settlement_masks.vrt", [SETTLEMENT])
    settlement = bands[SETTLEMENT]
    cell_ha = grid.transform.a**2 / 10_000
    size_class = settlement_size_class(settlement, cell_ha)

    rows = []
    for composite in COMPOSITES:
        distance = read_bands(layers / "surface_distance_vegetation.vrt", [composite])[0][composite]
        for radius in cfg["neighbourhood"]["focal_radius_m"]:
            name = f"{composite}__r{radius:g}m"
            share = read_bands(layers / "focal_share.vrt", [name])[0][name]
            ratio_bands, ratio_grid = read_bands(exploration / f"edge_ratio__{SETTLEMENT}__{name}.tif")
            check_same_grid(grid, ratio_grid)
            for share_min in SHARES:
                level = intermix_levels(
                    settlement, distance, share, ratio_bands[name], REACH_M, share_min, RATIOS
                )
                for size_index, size in [(None, "all"), *enumerate(SIZE_LABELS)]:
                    of_size = level if size_index is None else level[size_class == size_index]
                    counts = np.bincount(of_size.ravel(), minlength=3 + len(RATIOS))
                    in_reach = counts[1:].sum()
                    for index, ratio_min in enumerate([0, *RATIOS]):  # 0 = share only
                        cells = counts[2 + index:].sum()
                        rows.append({
                            "composite": composite, "radius_m": radius, "share_min": share_min,
                            "ratio_min": ratio_min, "settlement_size": size,
                            "in_reach_ha": round(in_reach * cell_ha), "intermix_ha": round(cells * cell_ha),
                            "share_of_in_reach": round(cells / in_reach, 3),
                        })
                if share_min in MAP_SHARES.get(radius, []):
                    suffix = "" if share_min == 0.5 else f"__share{share_min * 100:.0f}"
                    path = write_bands(
                        exploration / f"intermix__{name}{suffix}.tif", {name: level}, grid, "uint8", 0, tags
                    )
                    copy_style(Path(cfg["python"]["style_dir"]) / "intermix.qml", path)
                    print(f"Wrote {path}")

    table = pd.DataFrame(rows)
    table_path = Path(cfg["output_dir"]) / cfg["run_name"] / "intermix_sweep.csv"
    table.to_csv(table_path, index=False)
    print(f"Wrote {table_path}\n")
    at_500 = table[(table.radius_m == 500) & (table.share_min >= 0.5)]
    print(at_500.pivot_table(
        index=["composite", "ratio_min", "share_min"], columns="settlement_size", values="intermix_ha").to_string())


if __name__ == "__main__":
    main()
