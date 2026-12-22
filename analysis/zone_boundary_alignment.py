"""Do LSOA boundaries follow settlement edges, and how much do LSOAs vary in size?

Exploratory, a first look at the modifiable areal unit problem (wiki:
Validation, "Zones and the MAUP"). Run after snakemake, from the project root:

    python analysis/zone_boundary_alignment.py [--run london_se_rui_2022]

Compares the urban edge (settlement of at least --settlement-ha facing
vegetation) with the same edge moved 250-1000 m in random directions; see
src/ukrui/zone_alignment.py. Writes to <output_dir>/<run>/:
    zone_boundary_alignment.csv
        composite, edge_km (of settlement cells inside the zones), measure, actual, moved_mean, moved_min, moved_max (over the moves)
    zone_size_quantiles.csv
        quantile, area_ha

Not yet run for England, where memory use is untested (the distance layer is
8 bytes a cell, about 5 GB, plus what the distance search needs).
"""

import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from rasterio.features import rasterize

from ukrui.config import load_run_config
from ukrui.io import read_bands
from ukrui.zone_alignment import boundary_distance, edge_side_cells, near_share, random_shifts, split_share

COMPOSITES = ["veg_no_arable", "veg_all"]
WITHIN_M = [50, 100]
MOVES, MIN_MOVE_M, MAX_MOVE_M, SEED = 30, 250, 1000, 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    parser.add_argument("--settlement-ha", type=float, default=5, help="minimum settlement size (default 5)")
    args = parser.parse_args()
    cfg = load_run_config("config/config.yml", args.run)
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    out_dir = Path(cfg["output_dir"]) / cfg["run_name"]

    bands, grid = read_bands(
        run_dir / "neighbourhood" / "settlement_masks.vrt", [f"settlement_{args.settlement_ha:g}ha"]
    )
    settlement = next(iter(bands.values()))
    cell = grid.transform.a

    # Each cell belongs to the zone holding its centre.
    # The primary zone set's zones (data/derived/<run>/zones/<set>.gpkg since 2026-12-22).
    polygons = gpd.read_file(run_dir / "zones" / f"{cfg['primary_zone_set']}.gpkg", layer="zones").to_crs(grid.crs)
    shapes = ((shape, i + 1) for i, shape in enumerate(polygons.geometry))
    zones = rasterize(shapes, out_shape=settlement.shape, transform=grid.transform, fill=0, dtype="int32")
    distance = boundary_distance(zones, cell)
    moves = random_shifts(MOVES, MIN_MOVE_M, MAX_MOVE_M, cell, np.random.default_rng(SEED))

    rows = []
    for composite in COMPOSITES:
        bands, _ = read_bands(run_dir / "neighbourhood" / "masks_vegetation.vrt", [composite])
        sides = edge_side_cells(settlement, bands[composite])
        # Each edge cell once, however many of its sides face vegetation.
        is_edge = np.zeros(settlement.shape, dtype=bool)
        for r, c, *_ in sides:
            is_edge[r, c] = True
        edge_cells = np.nonzero(is_edge)

        measures = {"sides_split_between_zones": lambda shift: split_share(sides, zones, shift)}
        for within_m in WITHIN_M:
            measures[f"cells_within_{within_m}m_of_boundary"] = (
                lambda shift, within_m=within_m: near_share(edge_cells, distance, zones, within_m, shift)
            )
        edge_km = sum((zones[r, c] > 0).sum() for r, c, *_ in sides) * cell / 1000
        for name, measure in measures.items():
            moved = [measure(shift) for shift in moves]
            rows.append((composite, edge_km, name, measure((0, 0)), np.mean(moved), min(moved), max(moved)))

    table = pd.DataFrame(
        rows, columns=["composite", "edge_km", "measure", "actual", "moved_mean", "moved_min", "moved_max"]
    ).round(4)
    table.to_csv(out_dir / "zone_boundary_alignment.csv", index=False)

    sizes = (polygons.area / 10_000).quantile([0, 0.05, 0.25, 0.5, 0.75, 0.95, 1]).round(1)
    sizes.rename_axis("quantile").rename("area_ha").to_csv(out_dir / "zone_size_quantiles.csv")
    print(table.to_string(index=False))
    print(sizes.to_string())


if __name__ == "__main__":
    main()
