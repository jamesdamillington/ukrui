"""Does the minimum patch size for classic interface act alike across England?

Exploratory. Run after analysis/map_classic.py, from the project root:

    python analysis/classic_by_fire_service.py [--run england_rui_2022] [--reach-m 100]

Adds up the codes of exploration/classic__<composite>__d<reach>m.tif in
each fire and rescue service area (cells go to the area holding them).
Writes <output_dir>/<run>/classic_by_fire_service.csv:
    composite, FRA22NM, in_reach_ha (settlement within d of vegetation,
    codes 1-6), isolated_ha, intermix_ha, classic_<L>ha (classic with a
    minimum patch of L ha; L = 0 is any patch), and share_<L>ha (classic as
    a share of in_reach_ha).
"""

import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from rasterio.features import rasterize

from ukrui.config import load_run_config
from ukrui.io import read_bands

FIRE_SERVICES = "data/Boundaries/FRS/FRA_DEC_2022_England_BFC.shp"
ISOLATED, INTERMIX = 5, 6  # codes of the classic maps; 1-4 are classic by patch size


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    parser.add_argument("--reach-m", type=float, default=100)
    args = parser.parse_args()
    cfg = load_run_config("config/config.yml", args.run)
    exploration = Path(cfg["derived_dir"]) / cfg["run_name"] / "exploration"
    min_has = [0, *cfg["neighbourhood"]["large_patch_ha"]]

    rows, zone, services = [], None, None
    for composite in cfg["neighbourhood"]["vegetation_composites"]:
        bands, grid = read_bands(exploration / f"classic__{composite}__d{args.reach_m:g}m.tif")
        coded = next(iter(bands.values()))
        cell_ha = grid.transform.a**2 / 10_000
        if zone is None:
            services = gpd.read_file(FIRE_SERVICES)[["FRA22NM", "geometry"]].to_crs(grid.crs)
            shapes = ((shape, i + 1) for i, shape in enumerate(services.geometry))
            zone = rasterize(shapes, out_shape=coded.shape, transform=grid.transform, fill=0, dtype="uint8")
        # Cells per area (rows) and code (columns 0-6), in one pass.
        counts = np.bincount(zone.ravel().astype(np.int64) * 7 + coded.ravel(), minlength=(len(services) + 1) * 7)
        counts = counts.reshape(-1, 7) * cell_ha
        for i, name in enumerate(services.FRA22NM, start=1):
            row = {"composite": composite, "FRA22NM": name, "in_reach_ha": counts[i, 1:].sum(),
                   "isolated_ha": counts[i, ISOLATED], "intermix_ha": counts[i, INTERMIX]}
            for index, min_ha in enumerate(min_has):
                # Classic under L counts every code from L's upwards (1-4).
                row[f"classic_{min_ha:g}ha"] = counts[i, index + 1:ISOLATED].sum()
            rows.append(row)

    table = pd.DataFrame(rows)
    for min_ha in min_has:
        table[f"share_{min_ha:g}ha"] = (table[f"classic_{min_ha:g}ha"] / table.in_reach_ha).round(3)
    table = table.round({c: 0 for c in table.columns if c.endswith("_ha")})
    path = Path(cfg["output_dir"]) / cfg["run_name"] / "classic_by_fire_service.csv"
    table.to_csv(path, index=False)
    print(f"Wrote {path}\n")
    shares = [f"share_{h:g}ha" for h in min_has]
    for composite in cfg["neighbourhood"]["vegetation_composites"]:
        print(f"\n{composite}: classic share of settlement within d, by minimum patch size")
        print(table[table.composite == composite].set_index("FRA22NM")[shares].round(2).to_string())


if __name__ == "__main__":
    main()
