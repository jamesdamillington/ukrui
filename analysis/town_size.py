"""What size of settlement, in hectares, counts as a town?

Supports the minimum town size used for isolated interface. Compares LCM
settlement area with two official measures for England:
    - population: each LSOA's Census 2021 residents are shared equally among
      its built cells and summed per settlement (an approximation: density
      varies within an LSOA). The Rural Urban Classification (RUC) 2021 calls
      built-up areas of 10,000 people or more urban, and of 75,000 or more a
      major town or city;
    - the RUC 2021 class of each LSOA. An LSOA is put in a town here if at
      least half its built cells are in settlements of at least a given size.

Run after snakemake, from the project root:

    python analysis/town_size.py [--run england_rui_2022]

Needs data/Census/census2021-ts001-lsoa.csv (Nomis bulk download, table
TS001). Writes to <output_dir>/<run>/:
    town_size_population.csv  settlements at or above each size, and how many
                              reach the official populations
    town_size_ruc.csv         agreement with the RUC, per size
    town_size_ruc_isolated.csv  where isolated settlement (config
                              neighbourhood: isolated) falls in the RUC
"""

import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from rasterio.features import rasterize

from ukrui.config import load_run_config
from ukrui.io import read_bands
from ukrui.isolated import isolated_cells
from ukrui.patches import patch_ids

LSOAS = "data/Boundaries/LSOA_2021/BFC_2021_LSOA_Boundary_England.shp"
RUC = "data/Boundaries/LSOA_2021/LSOA_2021_England_BSC_V4_to_Rural_Urban_Classification.shp"
CENSUS = "data/Census/census2021-ts001-lsoa.csv"
CENSUS_TOTAL = "Residence type: Total; measures: Value"
SIZES_HA = [20, 50, 100, 200, 250, 300, 400, 500, 1000, 1750]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", default="england_rui_2022")
    args = parser.parse_args()
    cfg = load_run_config("config/config.yml", args.run)
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    nb = cfg["neighbourhood"]
    out_dir = Path(cfg["output_dir"]) / cfg["run_name"]

    lsoas = gpd.read_file(LSOAS)[["CODE", "geometry"]]
    ruc = gpd.read_file(RUC, ignore_geometry=True).set_index("LSOA21CD")
    census = pd.read_csv(CENSUS).set_index("geography code")[CENSUS_TOTAL]
    lsoas["population"] = lsoas["CODE"].map(census)
    lsoas["ruc"] = lsoas["CODE"].map(ruc["RUC21NM"])
    lsoas["urban"] = lsoas["CODE"].map(ruc["Urban_rura"]) == "Urban"
    if lsoas[["population", "ruc"]].isna().any().any():
        raise SystemExit("Some LSOAs have no population or RUC class.")

    bands, grid = read_bands(run_dir / "neighbourhood" / "roads.vrt", ["built"])
    ids, n = patch_ids(bands.pop("built"), nb["patch_directions"])
    cell = grid.transform.a
    cell_ha = cell**2 / 10_000
    cells = np.flatnonzero(ids)
    settlement = ids.ravel()[cells]
    # LSOA of each built cell: 1, 2, ... in table order; 0 = outside England.
    lsoa = rasterize(
        zip(lsoas.geometry, range(1, len(lsoas) + 1)), out_shape=ids.shape, transform=grid.transform, dtype="int32"
    ).ravel()[cells]

    area = np.bincount(settlement, minlength=n + 1) * cell_ha
    built_cells = np.bincount(lsoa, minlength=len(lsoas) + 1)
    per_cell = np.append(0, lsoas["population"]) / np.maximum(built_cells, 1)
    population = np.bincount(settlement, weights=per_cell[lsoa], minlength=n + 1)
    in_england = np.bincount(settlement, weights=lsoa > 0, minlength=n + 1) * cell_ha > 0.9 * area

    rows, agreement = [], []
    has_built = built_cells[1:] > 0
    people, urban = lsoas["population"].to_numpy(), lsoas["urban"].to_numpy()
    for size in SIZES_HA:
        big = (area >= size) & in_england
        rows.append({
            "size_ha": size, "settlements": big.sum(), "median_population": np.median(population[big]).round(),
            **{f"of_which_{p}": (big & (population >= p)).sum() for p in (10_000, 75_000)},
            **{f"smaller_with_{p}": (~big & in_england & (population >= p)).sum() for p in (10_000, 75_000)},
        })
        in_big = np.bincount(lsoa, weights=area[settlement] >= size, minlength=len(lsoas) + 1)[1:]
        town = has_built & (in_big >= 0.5 * built_cells[1:])
        agreement.append({
            "size_ha": size, "lsoas_agree": (town == urban).mean(),
            "urban_lsoas_in_town": town[urban].mean(), "rural_lsoas_not_in_town": (~town[~urban]).mean(),
            "people_agree": people[town == urban].sum() / people.sum(),
            "urban_lsoas_missed": (urban & ~town).sum(), "rural_lsoas_in_town": (~urban & town).sum(),
        })

    rule, min_ha = nb["isolated"], min(nb["min_settlement_ha"])
    isolated = isolated_cells(
        ids, cell, min_ha, rule["max_settlement_ha"], rule["town_min_ha"], rule["default_distance_m"]
    ).ravel()[cells]
    small = (area >= min_ha) & (area < rule["max_settlement_ha"])
    built = pd.DataFrame({"ruc": np.append("outside England", lsoas["ruc"])[lsoa],
                          "small": small[settlement], "isolated": isolated})
    by_class = built.groupby("ruc")[["small", "isolated"]].sum() * cell_ha
    by_class["share_isolated"] = by_class["isolated"] / by_class["small"]

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, data in [("town_size_population", pd.DataFrame(rows)), ("town_size_ruc", pd.DataFrame(agreement)),
                       ("town_size_ruc_isolated", by_class.reset_index())]:
        data.round(3).to_csv(out_dir / f"{name}.csv", index=False)
        print(f"{name}.csv\n{data.round(3).to_string(index=False)}\n")


if __name__ == "__main__":
    main()
