"""Does the default intermix rule behave alike across the country?

Exploratory. Run after analysis/map_intermix.py, from the project root:

    python analysis/intermix_by_fire_service.py [--run england_rui_2022]

Adds up the cells of exploration/intermix_pair__<composite>.tif (settlement
within 100 m of vegetation, labelled isolated, intermix or other) in each fire
and rescue service area. Writes:
    <output_dir>/<run>/intermix_by_fire_service.csv
        composite, FRA22NM, isolated_ha, intermix_ha, other_ha, in_reach_ha
        (their sum), intermix_share and isolated_share (of in_reach_ha)
    <output_dir>/<run>/intermix_example_places.csv
        the 2 km square with most intermix settlement in each area, with its
        centre in British National Grid and in EPSG:3857 (for QGIS)
Squares are assigned to the area holding their centre, cells to the area
holding theirs. "Other" is what is left for classic interface and islands.
"""

import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from rasterio.features import rasterize

from ukrui.config import load_run_config
from ukrui.io import read_bands

COMPOSITES = ["veg_no_arable", "veg_all"]
FIRE_SERVICES = "data/Boundaries/FRS/FRA_DEC_2022_England_BFC.shp"
OTHER, INTERMIX, ISOLATED = 1, 2, 5  # settlement codes of intermix_pair
SQUARE_M = 2000


def square_totals(mask, cells):
    """Number of TRUE cells in each square of cells x cells (edges cut off)."""
    rows, cols = (n // cells for n in mask.shape)
    trimmed = mask[: rows * cells, : cols * cells]
    return trimmed.reshape(rows, cells, cols, cells).sum(axis=(1, 3), dtype=np.int64)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    args = parser.parse_args()
    cfg = load_run_config("config/config.yml", args.run)
    exploration = Path(cfg["derived_dir"]) / cfg["run_name"] / "exploration"
    out_dir = Path(cfg["output_dir"]) / cfg["run_name"]

    areas, places, zone = [], [], None
    for composite in COMPOSITES:
        bands, grid = read_bands(exploration / f"intermix_pair__{composite}.tif")
        pair = next(iter(bands.values()))
        cell = grid.transform.a
        if zone is None:
            services = gpd.read_file(FIRE_SERVICES)[["FRA22NM", "geometry"]].to_crs(grid.crs)
            shapes = ((shape, i + 1) for i, shape in enumerate(services.geometry))
            zone = rasterize(shapes, out_shape=pair.shape, transform=grid.transform, fill=0, dtype="uint8")
        # One count for each pair of area and code (codes are 0-6).
        key = zone * np.uint16(7) + pair
        counts = np.bincount(key.ravel(), minlength=7 * (len(services) + 1)).reshape(-1, 7)[1:]
        areas.append(pd.DataFrame({
            "composite": composite, "FRA22NM": services["FRA22NM"],
            "isolated_ha": counts[:, ISOLATED], "intermix_ha": counts[:, INTERMIX], "other_ha": counts[:, OTHER],
        }))

        n = int(SQUARE_M / cell)
        intermix = square_totals(pair == INTERMIX, n)
        centre_zone = zone[n // 2 :: n, n // 2 :: n][: intermix.shape[0], : intermix.shape[1]]
        for i, name in enumerate(services["FRA22NM"]):
            inside = np.where(centre_zone == i + 1, intermix, 0)
            row, col = np.unravel_index(inside.argmax(), inside.shape)
            x, y = grid.transform * ((col + 0.5) * n, (row + 0.5) * n)
            places.append((composite, name, inside.max() * cell**2 / 10_000, x, y))

    table = pd.concat(areas)
    ha = ["isolated_ha", "intermix_ha", "other_ha"]
    table[ha] = table[ha] * cell**2 / 10_000
    table["in_reach_ha"] = table[ha].sum(axis=1)
    table["intermix_share"] = table["intermix_ha"] / table["in_reach_ha"]
    table["isolated_share"] = table["isolated_ha"] / table["in_reach_ha"]
    # An area the run does not cover has no settlement in reach.
    table = table[table["in_reach_ha"] > 0].round(3)
    table.to_csv(out_dir / "intermix_by_fire_service.csv", index=False)

    places = pd.DataFrame(places, columns=["composite", "FRA22NM", "intermix_ha", "bng_x", "bng_y"])
    places = places[places["intermix_ha"] > 0]
    web = gpd.GeoSeries(gpd.points_from_xy(places["bng_x"], places["bng_y"]), crs=grid.crs).to_crs(3857)
    places["web_x"], places["web_y"] = web.x.to_numpy(), web.y.to_numpy()
    places.round(0).to_csv(out_dir / "intermix_example_places.csv", index=False)

    shares = table.pivot(index="FRA22NM", columns="composite", values=["intermix_share", "isolated_share"])
    print(shares.sort_values(("intermix_share", "veg_all")).to_string())
    totals = table.groupby("composite")[ha + ["in_reach_ha"]].sum()
    print(totals.assign(intermix_share=totals["intermix_ha"] / totals["in_reach_ha"]).round(3).to_string())
    print(places.round(0).to_string(index=False))


if __name__ == "__main__":
    main()
