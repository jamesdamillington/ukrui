"""How far small settlements are from towns: the isolated interface rule.

Exploratory. Run after snakemake, from the project root:

    python analysis/map_isolation.py [--run london_se_rui_2022] [--roads-as-settlement]
        [--town-ha 200]

Sizes and distances are in config neighbourhood: isolated. Small = below the
maximum size of an isolated settlement; medium = from there to 100 ha, shown
to compare larger villages, which are not isolated under the rule.
Settlements are built
patches before barrier road lines are cut out, so a road does not split a
town in two. Each is assigned to the fire and rescue service area holding its
mean position; those outside England are dropped. Writes:
    <derived_dir>/<run>/exploration/isolation__town_<size>ha.tif
        1-4: small settlement under 2, 2-5, 5-10, over 10 km from a town;
        5-8: the same distances for a medium settlement;
        9: 100 ha up to a town; 10: town
    <derived_dir>/<run>/exploration/isolation_rules.tif (default town size
        only): small settlement that is 1 not isolated, 2 isolated except
        under the extra condition (near a settlement of 100 ha or more), 3
        isolated with and without it; 4: 20-100 ha; 5: 100 ha up to a town;
        6: town
    <output_dir>/<run>/isolation_by_fire_service__town_<size>ha.csv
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
from ukrui.isolated import isolated_by_rule, settlement_isolation
from ukrui.outputs import git_commit, provenance_tags
from ukrui.patches import patch_ids

MEDIUM_HA = 100
FIRE_SERVICES = "data/Boundaries/FRS/FRA_DEC_2022_England_BFC.shp"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    parser.add_argument("--roads-as-settlement", action="store_true")
    parser.add_argument("--town-ha", type=float, help="try another town size (default: the config's)")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    nb = cfg["neighbourhood"]
    rule, min_ha = nb["isolated"], min(nb["min_settlement_ha"])
    small_ha, town_ha, distances = rule["max_settlement_ha"], rule["default_town_min_ha"], rule["distance_m"]
    if args.town_ha:
        town_ha = args.town_ha
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    source = "masks_base" if args.roads_as_settlement else "roads"
    suffix = "_roads" if args.roads_as_settlement else ""
    bands, grid = read_bands(run_dir / "neighbourhood" / f"{source}.vrt", ["built"])
    ids, n = patch_ids(bands.pop("built"), cfg["neighbourhood"]["patch_directions"])
    cell = grid.transform.a
    table = settlement_isolation(ids, cell, min_ha, MEDIUM_HA, [town_ha])
    table["size"] = np.where(table["area_ha"] < small_ha, "small", "medium")

    x, y = grid.transform * (table["col"].to_numpy() + 0.5, table["row"].to_numpy() + 0.5)
    points = gpd.GeoDataFrame(table, geometry=gpd.points_from_xy(x, y), crs=grid.crs)
    services = gpd.read_file(FIRE_SERVICES)[["FRA22NM", "geometry"]].to_crs(grid.crs)
    table = pd.DataFrame(points.sjoin(services, predicate="within").drop(columns=["geometry", "index_right"]))

    rows = []
    for distance in distances:
        far = table[f"distance_to_{town_ha:g}ha_m"] > distance
        summary = table.assign(far_ha=table["area_ha"].where(far, 0), far=far).groupby(["FRA22NM", "size"]).agg(
            settlements=("id", "size"), total_ha=("area_ha", "sum"),
            isolated_settlements=("far", "sum"), isolated_ha=("far_ha", "sum"),
        )
        rows.append(summary.assign(distance_m=distance).reset_index())
    result = pd.concat(rows).round(1)
    out = Path(cfg["output_dir"]) / cfg["run_name"] / f"isolation_by_fire_service__town_{town_ha:g}ha{suffix}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(out, index=False)

    cells = np.flatnonzero(ids)
    cell_ids = ids.ravel()[cells]
    area = np.bincount(cell_ids) * cell**2 / 10_000
    tags = provenance_tags(cfg["run_name"], git_commit("."))
    code = np.zeros(n + 1, dtype=np.uint8)
    code[area >= MEDIUM_HA], code[area >= town_ha] = 9, 10
    distance_class = np.digitize(table[f"distance_to_{town_ha:g}ha_m"], distances, right=True)
    code[table["id"]] = np.where(table["size"] == "small", 1, 5) + distance_class
    layer = np.zeros(ids.shape, dtype=np.uint8)
    layer.ravel()[cells] = code[cell_ids]
    path = write_bands(
        run_dir / "exploration" / f"isolation__town_{town_ha:g}ha{suffix}.tif", {"isolation": layer}, grid,
        "uint8", 0, tags,
    )
    copy_style(Path(cfg["python"]["style_dir"]) / "isolation.qml", path)

    if town_ha == rule["default_town_min_ha"]:
        without = isolated_by_rule(ids, cell, min_ha, rule, use_nearby=False).ravel()[cells]
        with_nearby = isolated_by_rule(ids, cell, min_ha, rule, use_nearby=True).ravel()[cells]
        size_code = np.digitize(area, [min_ha, small_ha, MEDIUM_HA, town_ha])  # 0 = too small
        rules = np.array([0, 1, 4, 5, 6], dtype=np.uint8)[size_code][cell_ids]
        rules[without], rules[with_nearby] = 2, 3
        layer = np.zeros(ids.shape, dtype=np.uint8)
        layer.ravel()[cells] = rules
        path = write_bands(
            run_dir / "exploration" / f"isolation_rules{suffix}.tif", {"isolation_rules": layer}, grid,
            "uint8", 0, tags,
        )
        copy_style(Path(cfg["python"]["style_dir"]) / "isolation_rules.qml", path)
        in_code = np.bincount(rules, minlength=7) * cell**2 / 10_000
        print(f"Whole raster: isolated {in_code[2] + in_code[3]:.0f} ha, or {in_code[3]:.0f} ha with the extra condition")

    total = result.groupby(["size", "distance_m"])[
        ["settlements", "total_ha", "isolated_settlements", "isolated_ha"]].sum()
    total["isolated_share_of_ha"] = (total["isolated_ha"] / total["total_ha"]).round(3)
    print(f"{cfg['run_name']}{suffix}\n{total.to_string()}\nWrote {out}")


if __name__ == "__main__":
    main()
