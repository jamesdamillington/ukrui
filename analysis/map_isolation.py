"""How far small settlements are from major ones, for defining isolated interface.

Exploratory. Run after snakemake, from the project root:

    python analysis/map_isolation.py [--run london_se_rui_2022] [--roads-as-settlement]

Small = under 20 ha (decided 2026-12-16, the minimum of OS Open Built Up
Areas); medium = 20-100 ha, measured to see whether remote villages of that
size should also be isolated; major = at least 100, 500 or 1,000 ha
(candidates). Settlements are built
patches before barrier road lines are cut out, so a road does not split a
town in two. Each is assigned to the fire and rescue service area holding its
mean position; those outside England are dropped. Writes:
    <derived_dir>/<run>/exploration/isolation__major_<size>ha.tif
        1-4: small settlement under 1, 1-2, 2-5, over 5 km from a major one;
        5-8: the same distances for a medium settlement;
        9: 100 ha up to the major size; 10: major
    <output_dir>/<run>/isolation_by_fire_service.csv
--roads-as-settlement uses LCM built land before major roads are removed, for
runs without the roads layers; outputs get the suffix _roads.
"""

import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from ukrui.config import load_run_config
from ukrui.io import copy_style, read_bands, write_bands
from ukrui.isolated import settlement_isolation
from ukrui.outputs import git_commit, provenance_tags
from ukrui.patches import patch_ids

MIN_HA, SMALL_HA, MEDIUM_HA = 0.4, 20, 100
MAJOR_HA = [100, 500, 1000]
DISTANCES_M = [1000, 2000, 5000]
FIRE_SERVICES = "data/Boundaries/FRS/FRA_DEC_2022_England_BFC.shp"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    parser.add_argument("--roads-as-settlement", action="store_true")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    source = "masks_base" if args.roads_as_settlement else "roads"
    suffix = "_roads" if args.roads_as_settlement else ""
    bands, grid = read_bands(run_dir / "neighbourhood" / f"{source}.vrt", ["built"])
    ids, n = patch_ids(bands.pop("built"), cfg["neighbourhood"]["patch_directions"])
    cell = grid.transform.a
    table = settlement_isolation(ids, cell, MIN_HA, MEDIUM_HA, MAJOR_HA)
    table["size"] = np.where(table["area_ha"] < SMALL_HA, "small", "medium")

    x, y = grid.transform * (table["col"].to_numpy() + 0.5, table["row"].to_numpy() + 0.5)
    points = gpd.GeoDataFrame(table, geometry=gpd.points_from_xy(x, y), crs=grid.crs)
    services = gpd.read_file(FIRE_SERVICES)[["FRA22NM", "geometry"]].to_crs(grid.crs)
    table = pd.DataFrame(points.sjoin(services, predicate="within").drop(columns=["geometry", "index_right"]))

    rows = []
    for major in MAJOR_HA:
        for distance in DISTANCES_M:
            far = table[f"distance_to_{major}ha_m"] > distance
            summary = table.assign(far_ha=table["area_ha"].where(far, 0), far=far).groupby(["FRA22NM", "size"]).agg(
                settlements=("id", "size"), total_ha=("area_ha", "sum"),
                isolated_settlements=("far", "sum"), isolated_ha=("far_ha", "sum"),
            )
            rows.append(summary.assign(major_ha=major, distance_m=distance).reset_index())
    result = pd.concat(rows).round(1)
    out = Path(cfg["output_dir"]) / cfg["run_name"] / f"isolation_by_fire_service{suffix}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(out, index=False)

    cells = np.flatnonzero(ids)
    cell_ids = ids.ravel()[cells]
    area = np.bincount(cell_ids) * cell**2 / 10_000
    tags = provenance_tags(cfg["run_name"], git_commit("."))
    for major in MAJOR_HA:
        code = np.zeros(n + 1, dtype=np.uint8)
        code[area >= MEDIUM_HA], code[area >= major] = 9, 10
        distance_class = np.digitize(table[f"distance_to_{major}ha_m"], DISTANCES_M, right=True)
        code[table["id"]] = np.where(table["size"] == "small", 1, 5) + distance_class
        layer = np.zeros(ids.shape, dtype=np.uint8)
        layer.ravel()[cells] = code[cell_ids]
        path = write_bands(
            run_dir / "exploration" / f"isolation__major_{major}ha{suffix}.tif", {"isolation": layer}, grid,
            "uint8", 0, tags,
        )
        copy_style(Path(cfg["python"]["style_dir"]) / "isolation.qml", path)

    total = result.groupby(["size", "major_ha", "distance_m"])[
        ["settlements", "total_ha", "isolated_settlements", "isolated_ha"]].sum()
    total["isolated_share_of_ha"] = (total["isolated_ha"] / total["total_ha"]).round(3)
    print(f"{cfg['run_name']}{suffix}\n{total.to_string()}\nWrote {out}")


if __name__ == "__main__":
    main()
