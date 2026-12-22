"""Map candidate intermix definitions on settlement cells, for QGIS.

Exploratory. Run after snakemake and analysis/map_edge_ratio.py, from the
project root:

    python analysis/map_intermix.py [--run london_se_rui_2022]

The definition is in src/ukrui/intermix.py. Maps fix reach d at 100 m and
show every edge ratio threshold at once, with one map per vegetation share:
50% at every radius, the other shares at the default radius only. The table
sweeps all combinations. Thresholds are in config neighbourhood: intermix.
Isolated settlement (config neighbourhood: isolated, default values) comes
first in the label order, so it is taken out of intermix. Islands are not yet taken out.

Writes to <derived_dir>/<run>/exploration/:
    intermix__<composite>__r<radius>m[__share<percent>].tif (no suffix =
        50%)   1 share below the minimum; 2 ratio below 1.5; 3 ratio 1.5-2;
        4 ratio 2-3; 5 ratio 3 or more; 6 isolated. The same cells are shown on every
        map of a composite.
    intermix_pair__<composite>.tif   the default rule on settlement and
        vegetation cells: 1 settlement in reach but not intermix; 2 intermix
        settlement; 3 vegetation within d whose nearest settlement is
        intermix; 4 vegetation within d whose nearest is other settlement;
        5 isolated settlement in reach; 6 vegetation within d whose nearest
        settlement is isolated.
and <output_dir>/<run>/intermix_sweep.csv: intermix area per combination, in
all settlements ("all") and by settlement size.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from map_edge_ratio import SIZE_LABELS, settlement_size_class
from ukrui.config import load_run_config
from ukrui.intermix import intermix_levels, label_vegetation
from ukrui.io import check_same_grid, copy_style, read_bands, write_bands
from ukrui.outputs import git_commit, provenance_tags

COMPOSITES = ["veg_no_arable", "veg_all"]
SETTLEMENT = "settlement_0.4ha"
REACH_M = 100

ISOLATED_LEVEL = 6  # code in the intermix maps


def default_isolated(layers, neighbourhood):
    """Isolated settlement cells under the default rule (config isolated:
    default_town_min_ha, default_distance_m, nearby_settlement), as
    ukrui.isolated.isolated_by_rule() gives them.

    Read from the pipeline's settlement_isolation layers (distance from each
    settlement smaller than the town to the nearest town; NaN elsewhere) rather
    than relabelling built land here, so these maps size settlements exactly
    as the pipeline does, water bridging included (changed 2026-12-22)."""
    rule = neighbourhood["isolated"]

    def distance_to_town(town_ha):
        band = f"town_{town_ha:g}ha"
        return read_bands(layers / "settlement_isolation.vrt", [band])[0][band]

    # The layer measures every settlement smaller than the town (2026-12-22,
    # for the setting axis), so the isolated size limit is applied here from
    # the settlement patch area. NaN (not settlement, or at least the town
    # size) compares False, so is never isolated.
    area = read_bands(layers / "settlement_patch_area.vrt", ["area_ha"])[0]["area_ha"]
    with np.errstate(invalid="ignore"):
        isolated = (area < rule["max_settlement_ha"]) & (
            distance_to_town(rule["default_town_min_ha"]) > rule["default_distance_m"])
        nearby = rule["nearby_settlement"]
        if nearby["use_by_default"]:
            isolated &= distance_to_town(nearby["min_ha"]) >= nearby["distance_m"]
    return isolated


def pair_map(level, isolated, settlement, vegetation, barrier, default_level, cell_size, reach_m, options):
    """Codes 1-6 of intermix_pair (see the module docstring)."""
    in_reach = level > 0
    # Label order: isolated (1), intermix (2), other settlement (3).
    labels = np.select([in_reach & isolated, level >= default_level, in_reach], [1, 2, 3], 0).astype(np.uint8)
    nearest = label_vegetation(labels, settlement, vegetation, barrier, cell_size, reach_m, **options)
    return np.select(
        [labels == 1, labels == 2, labels == 3, nearest == 1, nearest == 2, nearest == 3], [5, 2, 1, 6, 3, 4], 0
    ).astype(np.uint8)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    intermix = cfg["neighbourhood"]["intermix"]
    shares, ratios = intermix["share_min"], intermix["ratio_min"]
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    layers, exploration = run_dir / "neighbourhood", run_dir / "exploration"
    tags = provenance_tags(cfg["run_name"], git_commit("."))
    bands, grid = read_bands(layers / "settlement_masks.vrt", [SETTLEMENT])
    settlement = bands[SETTLEMENT]
    cell_ha = grid.transform.a**2 / 10_000
    size_class = settlement_size_class(settlement, cell_ha)

    barrier = read_bands(layers / "masks_base.vrt", ["barrier"])[0]["barrier"]
    isolated = default_isolated(layers, cfg["neighbourhood"])
    default = intermix["default"]
    default_level = 3 + ratios.index(default["ratio_min"])  # see intermix_levels()
    options = {
        "nodata_barrier": cfg["neighbourhood"]["nodata_barrier"],
        "block_corners": cfg["neighbourhood"]["block_barrier_corners"],
    }

    rows = []
    for composite in COMPOSITES:
        vegetation = read_bands(layers / "masks_vegetation.vrt", [composite])[0][composite]
        distance = read_bands(layers / "surface_distance_vegetation.vrt", [composite])[0][composite]
        for radius in cfg["neighbourhood"]["focal_radius_m"]:
            name = f"{composite}__r{radius:g}m"
            share = read_bands(layers / "focal_share.vrt", [name])[0][name]
            ratio_bands, ratio_grid = read_bands(exploration / f"edge_ratio__{SETTLEMENT}__{name}.tif")
            check_same_grid(grid, ratio_grid)
            for share_min in shares:
                level = intermix_levels(
                    settlement, distance, share, ratio_bands[name], REACH_M, share_min, ratios
                )
                not_isolated = np.where(isolated, 0, level)
                for size_index, size in [(None, "all"), *enumerate(SIZE_LABELS)]:
                    of_size = not_isolated if size_index is None else not_isolated[size_class == size_index]
                    counts = np.bincount(of_size.ravel(), minlength=3 + len(ratios))
                    in_reach = counts[1:].sum()
                    for index, ratio_min in enumerate([0, *ratios]):  # 0 = share only
                        cells = counts[2 + index:].sum()
                        rows.append({
                            "composite": composite, "radius_m": radius, "share_min": share_min,
                            "ratio_min": ratio_min, "settlement_size": size,
                            "in_reach_not_isolated_ha": round(in_reach * cell_ha), "intermix_ha": round(cells * cell_ha),
                            "share_of_in_reach": round(cells / in_reach, 3),
                        })
                if share_min == 0.5 or radius == intermix["default"]["radius_m"]:
                    suffix = "" if share_min == 0.5 else f"__share{share_min * 100:.0f}"
                    path = write_bands(
                        exploration / f"intermix__{name}{suffix}.tif", {name: np.where(isolated & (level > 0), ISOLATED_LEVEL, level)}, grid, "uint8", 0, tags
                    )
                    copy_style(Path(cfg["python"]["style_dir"]) / "intermix.qml", path)
                    print(f"Wrote {path}")

                if radius == default["radius_m"] and share_min == default["share_min"]:
                    pair = pair_map(
                        level, isolated, settlement, vegetation, barrier, default_level,
                        grid.transform.a, REACH_M, options,
                    )
                    path = write_bands(
                        exploration / f"intermix_pair__{composite}.tif", {"intermix_pair": pair}, grid, "uint8", 0, tags
                    )
                    copy_style(Path(cfg["python"]["style_dir"]) / "intermix_pair.qml", path)
                    areas = np.bincount(pair.ravel(), minlength=7)[1:] * cell_ha
                    print(f"Wrote {path}: ha in codes 1-6 = {areas.round().astype(int).tolist()}")

    table = pd.DataFrame(rows)
    table_path = Path(cfg["output_dir"]) / cfg["run_name"] / "intermix_sweep.csv"
    table.to_csv(table_path, index=False)
    print(f"Wrote {table_path}\n")
    at_default = table[table.radius_m == intermix["default"]["radius_m"]]
    print(at_default.pivot_table(
        index=["composite", "ratio_min", "share_min"], columns="settlement_size", values="intermix_ha").to_string())


if __name__ == "__main__":
    main()
