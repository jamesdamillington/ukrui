"""How many settlements, how much settlement area and how many people fall
in each settlement size class of the setting axis (hamlet, village, town,
city), and which named places land in each class.

Supports choosing the size cut points for the setting × form rule set
(wiki RUI definition, Setting axis; decided 2026-12-21: four size classes,
hamlet / village split 10 ha). Each boundary is varied one at a time from
the defaults (10, 100, 2,000 ha), as in the planned sweep.

Settlements are touching built cells (roads relabelled, 8 directions), as in
the pipeline's settlement_patch_area layer; the 0.4 ha minimum settlement
size applies. Population is approximate, as in analysis/town_size.py: each
LSOA's Census 2021 residents are shared equally among its built cells and
summed per settlement (density varies within an LSOA, and built land
includes gardens and parks).

Named places: each ONS Built-up Area (BUA 2022) in England is put in the
settlement under its centroid (BNG_E, BNG_N); a centroid off built land
takes the largest settlement within 250 m, or none. A large settlement
holds many BUAs (London holds dozens), so names show where a settlement
is, not its official extent.

Run after snakemake, from the project root (England on the local
workstation):

    python analysis/settlement_size_classes.py [--run england_rui_2022]

Writes to <output_dir>/<run>/:
    settlement_size_classes.csv      per cut-point set and class: settlements,
                                     area, estimated people (total, median,
                                     10th and 90th percentiles)
    settlement_size_classes_bua.csv  each English BUA with its settlement's
                                     area, estimated population and default class
"""

import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from rasterio.features import rasterize
from rasterio.transform import rowcol

from ukrui.config import load_run_config
from ukrui.io import read_bands
from ukrui.patches import patch_ids

LSOAS = "data/Boundaries/LSOA_2021/BFC_2021_LSOA_Boundary_England.shp"
CENSUS = "data/Census/census2021-ts001-lsoa.csv"
CENSUS_TOTAL = "Residence type: Total; measures: Value"
BUAS = "data/Boundaries/BUA_2022_GB/BUA_2022_GB.shp"
CLASSES = ["hamlet", "village", "town", "city"]
# Default cut points (ha): hamlet / village, village / town, town / city.
DEFAULT = (10, 100, 2000)
# Each boundary swept one at a time from the default.
SWEEP = {0: [5, 10, 20], 1: [50, 100, 200], 2: [1000, 2000, 5000]}
SEARCH_M = 250


def size_class(area: np.ndarray, cuts: tuple) -> np.ndarray:
    """Class index 0-3 (hamlet, village, town, city): each cut is the
    smallest area of the next class (>=)."""
    return np.searchsorted(np.asarray(cuts), area, side="right")


def cut_sets() -> list[tuple]:
    """The default cut points, then each boundary varied alone."""
    sets = [DEFAULT]
    for i, values in SWEEP.items():
        for v in values:
            cuts = list(DEFAULT)
            cuts[i] = v
            if tuple(cuts) not in sets:
                sets.append(tuple(cuts))
    return sets


def settlement_at(ids: np.ndarray, area: np.ndarray, row: int, col: int, radius: int) -> int:
    """Settlement id under a cell, or the largest within radius cells; 0 if none."""
    if not (0 <= row < ids.shape[0] and 0 <= col < ids.shape[1]):
        return 0
    if ids[row, col]:
        return int(ids[row, col])
    window = ids[max(row - radius, 0): row + radius + 1, max(col - radius, 0): col + radius + 1]
    found = np.unique(window[window > 0])
    return int(found[np.argmax(area[found])]) if found.size else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", default="england_rui_2022")
    args = parser.parse_args()
    cfg = load_run_config("config/config.yml", args.run)
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    nb = cfg["neighbourhood"]
    out_dir = Path(cfg["output_dir"]) / cfg["run_name"]

    lsoas = gpd.read_file(LSOAS)[["CODE", "geometry"]]
    census = pd.read_csv(CENSUS).set_index("geography code")[CENSUS_TOTAL]
    lsoas["population"] = lsoas["CODE"].map(census)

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
    keep = in_england & (area >= min(nb["min_settlement_ha"]))
    keep[0] = False

    rows = []
    for cuts in cut_sets():
        cls = size_class(area[keep], cuts)
        pop = population[keep]
        for k, name in enumerate(CLASSES):
            sel = cls == k
            q = np.percentile(pop[sel], [10, 50, 90]) if sel.any() else [np.nan] * 3
            rows.append({
                "cuts_ha": "/".join(str(c) for c in cuts), "default": cuts == DEFAULT, "class": name,
                "settlements": int(sel.sum()), "area_ha": area[keep][sel].sum().round(),
                "share_area": (area[keep][sel].sum() / area[keep].sum()).round(3),
                "people": pop[sel].sum().round(), "share_people": (pop[sel].sum() / pop.sum()).round(3),
                "people_p10": np.round(q[0]), "people_median": np.round(q[1]), "people_p90": np.round(q[2]),
            })
    classes = pd.DataFrame(rows)

    buas = gpd.read_file(BUAS, ignore_geometry=True)
    buas = buas[buas["BUA22CD"].str.startswith("E")].reset_index(drop=True)
    r, c = rowcol(grid.transform, buas["BNG_E"], buas["BNG_N"])
    radius = int(SEARCH_M // cell)
    sid = np.array([settlement_at(ids, area, ri, ci, radius) for ri, ci in zip(r, c)])
    found = (sid > 0) & keep[sid]
    buas["settlement_ha"] = np.where(found, area[sid], np.nan).round(1)
    buas["settlement_people"] = np.where(found, population[sid], np.nan).round()
    buas["class"] = np.where(found, np.array(CLASSES)[size_class(area[sid], DEFAULT)], "none")
    # BUAs sharing a settlement: how many, so a reader can tell a town of its
    # own from a suburb inside a city.
    buas["buas_in_settlement"] = buas.groupby(np.where(found, sid, -np.arange(1, len(sid) + 1)))[
        "BUA22CD"].transform("size")
    bua_out = buas[["BUA22CD", "BUA22NM", "BNG_E", "BNG_N", "settlement_ha", "settlement_people",
                    "class", "buas_in_settlement"]]

    out_dir.mkdir(parents=True, exist_ok=True)
    classes.to_csv(out_dir / "settlement_size_classes.csv", index=False)
    bua_out.to_csv(out_dir / "settlement_size_classes_bua.csv", index=False)
    print(classes.to_string(index=False))
    print(f"\nBUAs in England: {len(buas)}; by default class:\n{buas['class'].value_counts().to_string()}")


if __name__ == "__main__":
    main()
