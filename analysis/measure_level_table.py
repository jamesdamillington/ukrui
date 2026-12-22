"""Measure how large option B's level table would be (wiki Pipeline and
roadmap, zone summaries; discussed 2026-12-21).

Option B: Python codes every cell once by the level each RUI test reaches
(which swept thresholds it passes), and writes per zone the area of cells
with each combination of levels; R then applies type order for any
definition. This script builds that table for one run and reports its size,
so B can be chosen or rejected on evidence. It is a measurement, not a
pipeline step: zones are assigned by cell centre (exactextract's partial
cells would add a few rows at zone boundaries).

Levels (each counts how many swept thresholds a cell passes):
    settlement cells (settlement_0.4ha within the largest d of vegetation):
        reach_L<L>     d values within which a patch of >= L ha lies (L = 0
                       any patch, then large_patch_ha); 0-7
        size           classic minimum sizes S met by the settlement patch
        town_<T>ha     for settlements under the isolated maximum: distance
                       thresholds exceeded to the nearest town >= T; 9 for
                       larger settlements
        share, ratio   intermix vegetation share and edge ratio thresholds met
        island_<k>     d values within which an island patch of island set k
                       lies (default set only, or every distinct set)
    vegetation cells (within the largest d of settlement, or in an island
    patch of any set measured):
        reach          d values within which the nearest settlement cell lies
        in_island_<k>  in an island patch of set k
        + the nearest settlement cell's levels (255 if none in reach)

Usage, from the project root (ukrui env):
    python analysis/measure_level_table.py [--run RUN] [--composites veg_all ...]
        [--all-island-sets]
"""

import argparse
import itertools
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from rasterio.features import rasterize

from ukrui import MASK_NODATA
from ukrui.classic import large_patch_layer_name
from ukrui.config import load_run_config
from ukrui.distances import surface_distance
from ukrui.io import read_bands
from ukrui.islands import island_patch_ids

SETTLEMENT = "settlement_0.4ha"
NONE = 255  # vegetation cell with no settlement cell in reach


def count_met(values, thresholds, above=False):
    """How many thresholds each value meets: value <= t (distances within d,
    the default) or value >= t (above=True, shares and sizes). NaN meets none."""
    values = np.nan_to_num(values, nan=np.inf if not above else -np.inf)
    met = np.zeros(values.shape, dtype=np.uint8)
    for t in thresholds:
        met += (values >= t) if above else (values <= t)
    return met


def row_hash(columns):
    """64-bit hash of each row of uint8/int columns, for counting distinct
    rows quickly (collisions are vanishingly rare at these sizes)."""
    h = np.zeros(len(columns[0]), dtype=np.uint64)
    for col in columns:
        h = (h * np.uint64(1_000_003)) ^ col.astype(np.uint64)
    return h


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    parser.add_argument("--composites", nargs="+", help="default: all")
    parser.add_argument("--all-island-sets", action="store_true",
                        help="code every distinct island set, not just the default")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    nb = cfg["neighbourhood"]
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    layers = run_dir / "neighbourhood"
    out_dir = Path(cfg["output_dir"]) / cfg["run_name"]
    reach = sorted(nb["reach_distance_m"])
    max_d = max(reach)
    options = {"nodata_barrier": nb["nodata_barrier"], "block_corners": nb["block_barrier_corners"]}

    def band(file, name):
        return read_bands(layers / f"{file}.vrt", [name])[0][name]

    settlement_mask, grid = read_bands(layers / "settlement_masks.vrt", [SETTLEMENT])
    settlement_mask = settlement_mask[SETTLEMENT]
    barrier = band("masks_base", "barrier")
    zones = gpd.read_file(run_dir / "zones" / f"{cfg['primary_zone_set']}.gpkg", layer="zones")
    zone_index = rasterize(((g, i + 1) for i, g in enumerate(zones.geometry)), out_shape=settlement_mask.shape,
                           transform=grid.transform, fill=0, dtype="int32")

    # Composite-independent settlement levels.
    area = band("settlement_patch_area", "area_ha")
    size = count_met(area, nb["classic_min_settlement_ha"], above=True)
    iso = nb["isolated"]
    towns = sorted(set(iso["town_min_ha"]) | {iso["nearby_settlement"]["min_ha"]})
    town_levels = {}
    for t in towns:
        distance = band("settlement_isolation", f"town_{t:g}ha")
        # Distance thresholds exceeded; 9 for settlements too big to be isolated.
        level = np.zeros(distance.shape, dtype=np.uint8)
        for d in sorted(set(iso["distance_m"]) | {iso["nearby_settlement"]["distance_m"]}):
            level += distance > d
        town_levels[f"town_{t:g}ha"] = np.where(np.isnan(distance), 9, level).astype(np.uint8)
    nearest = band("nearest_settlement", SETTLEMENT)
    settlement_distance = band("surface_distance_settlement", SETTLEMENT)

    sides = pd.read_csv(layers / "vegetation_patch_sides.csv")
    pairs = pd.read_csv(layers / "vegetation_patch_road_pairs.csv")
    island = nb["island"]
    if args.all_island_sets:
        island_sets = list(itertools.product(island["enclosure_min"], island["floor_min"], nb["max_island_ha"]))
    else:
        default = island["default"]
        island_sets = [(default["enclosure_min"], default["floor_min"], default["max_ha"])]
    intermix = nb["intermix"]
    radius = f"r{intermix['default']['radius_m']:g}m"
    composites = args.composites or nb["vegetation_composites"]
    island_settlement_ha = nb["island_min_settlement_ha"][0]

    rows = []
    for composite in composites:
        start = time.time()
        vegetation = band("masks_vegetation", composite)
        is_vegetation = vegetation == 1
        ids = band("patch_ids_vegetation", composite)
        ids = np.nan_to_num(ids, nan=0).astype(np.int64)

        # Island sets that differ in their patches (several parameter sets
        # can give the same islands); one path search per distinct set.
        distinct = {}
        for params in island_sets:
            patch_set = tuple(island_patch_ids(sides, pairs, composite, island_settlement_ha, *params))
            distinct.setdefault(patch_set, []).append(params)
        island_reach, in_island = [], []
        for patch_set in distinct:
            is_island = np.isin(ids, np.array(patch_set, dtype=np.int64))
            target = is_island.astype(np.uint8)
            target[vegetation == MASK_NODATA] = MASK_NODATA
            distance = surface_distance(target, barrier, grid.cell_size, max_d, **options)
            island_reach.append(count_met(distance, reach))
            in_island.append(is_island & is_vegetation)
        del ids

        reach_levels = [count_met(band("surface_distance_vegetation", composite), reach)]
        for L in nb["large_patch_ha"]:
            reach_levels.append(count_met(
                band("surface_distance_large_patch", f"{composite}__{large_patch_layer_name(L)}"), reach))
        share = count_met(band("focal_share", f"{composite}__{radius}"), intermix["share_min"], above=True)
        ratio = count_met(band("edge_ratio", f"{composite}__{radius}"), intermix["ratio_min"], above=True)

        # Settlement cells in reach of vegetation at the largest d.
        settlement_cells = np.flatnonzero((settlement_mask == 1) & (reach_levels[0] > 0) & (zone_index > 0))
        settlement_columns = [*reach_levels, size, *town_levels.values(), share, ratio, *island_reach]
        settlement_table = [c.ravel() for c in settlement_columns]  # indexed by cell

        # Vegetation cells in reach of settlement, or in an island patch.
        any_island = np.logical_or.reduce(in_island) if in_island else np.zeros_like(is_vegetation)
        veg_reach = count_met(settlement_distance, reach)
        vegetation_cells = np.flatnonzero(is_vegetation & ((veg_reach > 0) | any_island) & (zone_index > 0))
        source = nearest.ravel()[vegetation_cells]
        has_source = (source >= 0) & (veg_reach.ravel()[vegetation_cells] > 0)
        safe_source = np.where(has_source, source, 0)

        def settlement_levels(cells):
            return [c[cells] for c in settlement_table]

        kinds = {
            "settlement": [np.zeros(len(settlement_cells), np.uint8), *settlement_levels(settlement_cells)],
            "vegetation": [
                np.ones(len(vegetation_cells), np.uint8),
                *[np.where(has_source, c, NONE).astype(np.uint8) for c in settlement_levels(safe_source)],
                veg_reach.ravel()[vegetation_cells],
                *[m.ravel()[vegetation_cells].astype(np.uint8) for m in in_island],
            ],
        }
        for kind, columns in kinds.items():
            cells = settlement_cells if kind == "settlement" else vegetation_cells
            zone = zone_index.ravel()[cells]
            h = row_hash([zone, *columns])
            unique, first, counts = np.unique(h, return_index=True, return_counts=True)
            table = pa.table({
                "zone": zone[first],
                **{f"c{i}": col[first] for i, col in enumerate(columns)},
                "area_ha": (counts * grid.cell_area_ha).astype(np.float32),
            })
            path = out_dir / "level_table_sample" / f"{composite}__{kind}__sets{len(distinct)}.parquet"
            path.parent.mkdir(parents=True, exist_ok=True)
            pq.write_table(table, path, compression="zstd")
            per_zone = pd.Series(zone[first]).value_counts()
            rows.append({
                "composite": composite, "kind": kind, "island_sets": len(island_sets),
                "distinct_island_sets": len(distinct), "cells": len(cells), "rows": len(unique),
                "rows_per_zone_median": per_zone.median(), "rows_per_zone_max": per_zone.max(),
                "columns": len(columns), "parquet_mb": round(path.stat().st_size / 1e6, 1),
            })
        print(f"{composite}: {len(distinct)} distinct island sets, {time.time() - start:.0f} s")

    summary = pd.DataFrame(rows)
    print(summary.to_string(index=False))
    print(f"\nTotal rows: {summary['rows'].sum():,}; Parquet {summary['parquet_mb'].sum():.0f} MB; "
          f"zones {len(zones):,}")
    name = "level_table_size_all_sets.csv" if args.all_island_sets else "level_table_size.csv"
    summary.to_csv(out_dir / name, index=False)


if __name__ == "__main__":
    main()
