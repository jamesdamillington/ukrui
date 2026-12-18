"""First map of all four RUI sub-types, on settlement and vegetation cells.

Exploratory (2026-12-18): one provisional value per parameter, to see the
four types together before the fire sweep. Run after snakemake and
analysis/map_edge_ratio.py, from the project root:

    python analysis/map_rui_types.py [--run london_se_rui_2022]

Label order (decided 2026-12-16): island, isolated, intermix, classic. A
settlement cell (patches of at least 0.4 ha) within surface reach d of
vegetation gets the first type it passes:
    island    within d of a vegetation patch that is an interface island
              (enclosure by settlements of at least 5 ha >= ENCLOSURE_MIN,
              settlement share of all its sides >= FLOOR_MIN, area at most
              max_island_ha);
    isolated  default isolated rule (src/ukrui/isolated.py);
    intermix  default intermix rule (src/ukrui/intermix.py);
    intermix  also any smaller settlement than CLASSIC_MIN_SETTLEMENT_HA
              (one map per value);
    classic   within d of a vegetation patch of at least CLASSIC_PATCH_HA
              (src/ukrui/classic.py);
    not RUI   within d of vegetation, but only of smaller patches that are
              not islands (decided 2026-12-18: not RUI; classic only with
              no minimum patch size).
Vegetation within d takes the type of the nearest settlement cell (decided
2026-12-16), except that every cell of an island patch is island.
Thresholds not yet chosen take the middle of their sweep; all are
provisional until the fire sweep.

Writes <derived_dir>/<run>/exploration/rui_types__<composite>__d<reach>m__classic<S>ha.tif
(codes: settlement 1 island, 2 isolated, 3 intermix, 4 classic, 5 not RUI;
vegetation 11-15 likewise; 0 elsewhere) and <output_dir>/<run>/rui_types_area.csv.
Not RUI (5, 15) is kept only as a diagnostic of what the four rules miss
(2026-12-18): summaries, maps and the fire sweep treat it as outside the RUI.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from map_classic import default_intermix
from map_intermix import SETTLEMENT, default_isolated
from ukrui import MASK_NODATA
from ukrui.classic import large_patch_layer_name
from ukrui.config import load_run_config
from ukrui.distances import surface_distance
from ukrui.intermix import label_vegetation
from ukrui.io import copy_style, read_bands, write_bands
from ukrui.outputs import git_commit, provenance_tags
from ukrui.patches import patch_area, patch_ids

REACH_M = 100
ENCLOSURE_MIN = 0.75  # swept 0.7, 0.75, 0.8
FLOOR_MIN = 0.25  # swept 0, 0.25, 0.5
CLASSIC_PATCH_HA = 50  # smallest of large_patch_ha; any patch is code 5
# Minimum settlement size for classic (2026-12-18): one map per value, to
# choose a default; smaller settlements in reach become intermix.
CLASSIC_MIN_SETTLEMENT_HA = [20, 50, 100]
TYPES = ["island", "isolated", "intermix", "classic", "not_rui"]
VEGETATION_OFFSET = 10  # vegetation codes = settlement codes + 10


def island_patch_ids(
    sides: pd.DataFrame, composite: str, settlement_ha: float, max_ha: float, road_lines_open: bool = True,
) -> np.ndarray:
    """Ids of vegetation patches that are interface islands (wiki: RUI
    definition, enclosure and island floor)."""
    p = sides[(sides.composite == composite) & (sides.min_settlement_ha == settlement_ha)]
    s, o, b = p.settlement_sides, p.other_sides, p.barrier_sides
    # Sides on built land that is not settlement count as open land, in
    # enclosure and the floor (leaving them out of enclosure was tried and
    # reverted on 2026-12-18).
    m = p.minor_built_sides if "minor_built_sides" in p else 0
    # Barrier road line sides (2026-12-18): open land, or left out like
    # rivers (config island_road_lines_open). Always in the floor.
    r = p.road_line_sides if "road_line_sides" in p else 0
    counted = s + o + m + (r if road_lines_open else 0)
    # Patches bordered only by barrier/NoData have no enclosure (NaN): not islands.
    enclosure = s / counted.where(counted > 0)
    floor = s / (s + o + b + m + r).where(s + o + b + m + r > 0)
    keep = (enclosure >= ENCLOSURE_MIN) & (floor >= FLOOR_MIN) & (p.area_ha <= max_ha)
    return p.patch_id[keep].to_numpy()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    nb = cfg["neighbourhood"]
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    layers, exploration = run_dir / "neighbourhood", run_dir / "exploration"
    tags = provenance_tags(cfg["run_name"], git_commit("."))
    options = {"nodata_barrier": nb["nodata_barrier"], "block_corners": nb["block_barrier_corners"]}

    bands, grid = read_bands(layers / "settlement_masks.vrt", [SETTLEMENT])
    settlement = bands[SETTLEMENT]
    cell, cell_ha = grid.transform.a, grid.transform.a**2 / 10_000
    barrier = read_bands(layers / "masks_base.vrt", ["barrier"])[0]["barrier"]
    isolated = default_isolated(layers, nb)
    # Area of each settlement cell's settlement, from built patches before
    # barrier road lines are cut out (as for the isolated rule).
    built, _ = read_bands(layers / "roads.vrt", ["built"])
    built_ids, n_built = patch_ids(built["built"], nb["patch_directions"])
    settlement_area = patch_area(built_ids, n_built, cell_ha)
    del built, built_ids
    sides = pd.read_csv(layers / "vegetation_patch_sides.csv")
    island_settlement_ha = nb["island_min_settlement_ha"][0]
    radius = f"r{nb['intermix']['default']['radius_m']:g}m"

    rows = []
    for composite in nb["vegetation_composites"]:
        def layer(file, band):
            return read_bands(layers / f"{file}.vrt", [band])[0][band]

        vegetation = layer("masks_vegetation", composite)
        any_distance = layer("surface_distance_vegetation", composite)
        large_distance = layer("surface_distance_large_patch",
                               f"{composite}__{large_patch_layer_name(CLASSIC_PATCH_HA)}")
        share = layer("focal_share", f"{composite}__{radius}")
        ratio_path = exploration / f"edge_ratio__{SETTLEMENT}__{composite}__{radius}.tif"
        ratio = next(iter(read_bands(ratio_path)[0].values()))

        # Island vegetation, and surface distance from it.
        ids = layer("patch_ids_vegetation", composite)
        ids = np.nan_to_num(ids, nan=0).astype(np.int64) if ids.dtype.kind == "f" else ids.astype(np.int64)
        is_island = np.isin(ids, island_patch_ids(sides, composite, island_settlement_ha, max(nb["max_island_ha"]),
                                                    road_lines_open=nb["island_road_lines_open"][0]))
        target = is_island.astype(np.uint8)
        target[vegetation == MASK_NODATA] = MASK_NODATA
        island_distance = surface_distance(target, barrier, cell, REACH_M, **options)
        del ids, target

        in_reach = (settlement == 1) & (any_distance <= REACH_M)
        is_intermix = default_intermix(settlement, any_distance, share, ratio, REACH_M, nb["intermix"])
        near_island, near_large = island_distance <= REACH_M, large_distance <= REACH_M
        del share, ratio, island_distance, large_distance

        for min_ha in CLASSIC_MIN_SETTLEMENT_HA:
            # Settlements too small for classic (and not island or isolated)
            # are intermix: the edge ratio cannot call a small place mixed.
            small = settlement_area < min_ha
            # Label order: the first condition met wins.
            labels = np.select(
                [near_island, isolated, is_intermix | small, near_large, np.True_], [1, 2, 3, 4, 5], 0,
            )
            labels = np.where(in_reach, labels, 0).astype(np.uint8)

            nearest = label_vegetation(labels, settlement, vegetation, barrier, cell, REACH_M, **options)
            vegetation_codes = np.where(is_island & (vegetation == 1), 1, nearest)
            coded = np.where(labels > 0, labels,
                             np.where(vegetation_codes > 0, vegetation_codes + VEGETATION_OFFSET, 0)).astype(np.uint8)
            del nearest, vegetation_codes, labels

            name = f"rui_types__{composite}__d{REACH_M:g}m__classic{min_ha:g}ha"
            path = write_bands(exploration / f"{name}.tif", {name: coded}, grid, "uint8", 0, tags)
            copy_style(Path(cfg["python"]["style_dir"]) / "rui_types.qml", path)
            counts = np.bincount(coded.ravel(), minlength=VEGETATION_OFFSET + len(TYPES) + 1) * cell_ha
            for code, type_name in enumerate(TYPES, start=1):
                rows.append({"composite": composite, "classic_min_settlement_ha": min_ha, "type": type_name,
                             "settlement_ha": round(counts[code]),
                             "vegetation_ha": round(counts[code + VEGETATION_OFFSET])})
            print(f"Wrote {path}")
            del coded

    table = pd.DataFrame(rows)
    table_path = Path(cfg["output_dir"]) / cfg["run_name"] / "rui_types_area.csv"
    table.to_csv(table_path, index=False)
    print(f"Wrote {table_path}\n")
    for value in ["settlement_ha", "vegetation_ha"]:
        print(f"\n{value}")
        print(table.pivot_table(index="type", columns=["composite", "classic_min_settlement_ha"], values=value)
              .loc[TYPES].to_string())


if __name__ == "__main__":
    main()
