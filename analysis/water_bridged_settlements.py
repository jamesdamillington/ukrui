"""Does joining settlement patches across narrow water fix settlements split
by rivers, without merging separate places?

Exploratory (not in the Snakefile). Settlement size from LCM only (decided
2026-12-21, wiki RUI definition, Setting axis) splits towns cut by a river:
York's built land is two patches (1,973 and 1,141 ha) either side of the
Ouse. Here water cells (LCM 13 saltwater, 14 freshwater) that a
morphological closing of built land would fill become bridges: built cells
joined through them count as one settlement for sizing. Bridge cells are not
settlement and add no area. Closing over any land was rejected because it
also merges neighbouring villages (around York from about 150 m).

Closing radius r cells bridges gaps up to about 2r cells (2r x 25 m); r = 1,
2, 3 are tested (about 50, 100, 150 m). Settlements are built cells (roads
relabelled, 8 directions) of at least the minimum settlement size, as in the
pipeline's settlement_patch_area layer.

Run after snakemake, from the project root (England on the local
workstation):

    python analysis/water_bridged_settlements.py [--run england_rui_2022]

Writes to <output_dir>/<run>/:
    water_bridged_classes.csv  per gap: settlements, area and share of
                               settlement area in each size class
    water_bridged_merges.csv   per gap, every merged settlement joining
                               settlements of at least the minimum size: how
                               many, area before (largest part) and after,
                               water class bridged, nearest BUA name,
                               location (BNG and EPSG:3857 for QGIS)
and to <derived_dir>/<run>/exploration/:
    water_bridges__r<r>.tif    bridge cells (13 saltwater, 14 freshwater)
    water_bridged_merges.fgb   merge points, for QGIS (Windows QGIS cannot
                               open GeoPackages on WSL)
"""

import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy import ndimage as ndi

from ukrui.config import load_run_config
from ukrui.io import read_bands, write_bands
from ukrui.patches import patch_ids

BUAS = "data/Boundaries/BUA_2022_GB/BUA_2022_GB.shp"
WATER = [13, 14]
RADII = [1, 2, 3]
CLASSES = ["hamlet", "village", "town", "city"]
CUTS_HA = (10, 100, 2000)  # default size cut points (wiki RUI definition)


def disk(radius: int) -> np.ndarray:
    """Round structuring element of the given radius in cells."""
    y, x = np.ogrid[-radius: radius + 1, -radius: radius + 1]
    return x * x + y * y <= radius * radius


def bridges(built: np.ndarray, water: np.ndarray, radius: int) -> np.ndarray:
    """Water cells that a closing of built land with a disk of radius cells
    fills: narrow water between built cells."""
    closed = ndi.binary_closing(built, structure=disk(radius), border_value=0)
    return closed & water & ~built


def size_class(area: np.ndarray) -> np.ndarray:
    """Class index 0-3 (hamlet, village, town, city) by the default cuts (>=)."""
    return np.searchsorted(np.asarray(CUTS_HA), area, side="right")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", default="england_rui_2022")
    args = parser.parse_args()
    cfg = load_run_config("config/config.yml", args.run)
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    nb = cfg["neighbourhood"]
    out_dir = Path(cfg["output_dir"]) / cfg["run_name"]
    explore = run_dir / "exploration"
    min_ha = min(nb["min_settlement_ha"])

    bands, grid = read_bands(run_dir / "neighbourhood" / "roads.vrt", ["built"])
    built = bands.pop("built") == 1
    lcm = read_bands(run_dir / "lcm_tiled.tif", ["class"])[0]["class"]
    water = np.isin(lcm, WATER)
    cell_ha = grid.transform.a ** 2 / 10_000

    cells = np.flatnonzero(built)
    base, n_base = patch_ids(built.astype("uint8"), nb["patch_directions"])
    base = base.ravel()[cells]
    base_area = np.bincount(base, minlength=n_base + 1) * cell_ha

    buas = gpd.read_file(BUAS, ignore_geometry=True)
    buas = buas[buas["BUA22CD"].str.startswith("E")]
    to_3857 = Transformer.from_crs(grid.crs, "EPSG:3857", always_xy=True)
    rows_out, merges = [], []

    def tabulate(label, area, gap_m):
        keep = area[label] >= min_ha
        a = area[np.unique(label[keep])]
        cls = size_class(a)
        for k, name in enumerate(CLASSES):
            rows_out.append({"gap_m": gap_m, "class": name, "settlements": int((cls == k).sum()),
                             "area_ha": a[cls == k].sum().round(),
                             "share_area": (a[cls == k].sum() / a.sum()).round(4)})

    tabulate(base, base_area, 0)
    for radius in RADII:
        gap_m = int(2 * radius * grid.transform.a)
        bridge = bridges(built, water, radius)
        write_bands(explore / f"water_bridges__r{radius}.tif",
                    {"bridge": np.where(bridge, lcm, 0).astype("uint8")}, grid, "uint8", 0)
        joined, n = patch_ids((built | bridge).astype("uint8"), nb["patch_directions"])
        merged = joined.ravel()[cells]
        area = np.bincount(merged, minlength=n + 1) * cell_ha
        tabulate(merged, area, gap_m)

        # Merged settlements made of two or more settlements of at least min_ha.
        pairs = pd.DataFrame({"merged": merged, "base": base})
        pairs = pairs[base_area[pairs["base"]] >= min_ha].drop_duplicates()
        parts = pairs.groupby("merged")["base"].agg(["size", lambda b: base_area[b].max()])
        parts.columns = ["parts", "largest_part_ha"]
        parts = parts[parts["parts"] >= 2]
        # Water class bridged: the commoner bridge class in each merged settlement.
        bridged = np.flatnonzero(bridge)
        b_label = joined.ravel()[bridged]
        salt = np.bincount(b_label, weights=lcm.ravel()[bridged] == 13, minlength=n + 1)
        total = np.bincount(b_label, minlength=n + 1)
        # Location: centroid of the merged settlement's built cells.
        r, c = np.divmod(cells, grid.width)
        count = np.bincount(merged, minlength=n + 1)
        rr = np.bincount(merged, weights=r, minlength=n + 1) / np.maximum(count, 1)
        cc = np.bincount(merged, weights=c, minlength=n + 1) / np.maximum(count, 1)
        idx = parts.index.to_numpy()
        x, y = grid.transform * (cc[idx] + 0.5, rr[idx] + 0.5)
        x3857, y3857 = to_3857.transform(x, y)
        bua_xy = buas[["BNG_E", "BNG_N"]].to_numpy()
        nearest = [buas["BUA22NM"].iloc[np.argmin((bua_xy[:, 0] - xi) ** 2 + (bua_xy[:, 1] - yi) ** 2)]
                   for xi, yi in zip(x, y)]
        merges.append(pd.DataFrame({
            "gap_m": gap_m, "parts": parts["parts"].to_numpy(),
            "largest_part_ha": parts["largest_part_ha"].round(1).to_numpy(), "merged_ha": area[idx].round(1),
            "gain_ha": (area[idx] - parts["largest_part_ha"].to_numpy()).round(1),
            "class_before": np.array(CLASSES)[size_class(parts["largest_part_ha"].to_numpy())],
            "class_after": np.array(CLASSES)[size_class(area[idx])],
            "saltwater_share": (salt[idx] / np.maximum(total[idx], 1)).round(2), "nearest_bua": nearest,
            "bng_x": np.round(x), "bng_y": np.round(y), "x_3857": np.round(x3857), "y_3857": np.round(y3857),
        }).sort_values("gain_ha", ascending=False))
        del bridge, joined

    classes = pd.DataFrame(rows_out)
    merges = pd.concat(merges, ignore_index=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    classes.to_csv(out_dir / "water_bridged_classes.csv", index=False)
    merges.to_csv(out_dir / "water_bridged_merges.csv", index=False)
    gpd.GeoDataFrame(merges, geometry=gpd.points_from_xy(merges["bng_x"], merges["bng_y"]), crs=grid.crs).to_file(
        explore / "water_bridged_merges.fgb", driver="FlatGeobuf")

    print(classes.pivot(index="class", columns="gap_m", values="settlements").loc[CLASSES].to_string())
    print(classes.pivot(index="class", columns="gap_m", values="share_area").loc[CLASSES].to_string())
    for gap_m, m in merges.groupby("gap_m"):
        changed = (m["class_before"] != m["class_after"]).sum()
        print(f"\ngap {gap_m} m: {len(m)} merged settlements, {changed} change class; "
              f"mostly saltwater: {(m['saltwater_share'] > 0.5).sum()}")
        print(m.head(25)[["parts", "largest_part_ha", "merged_ha", "class_before", "class_after",
                          "saltwater_share", "nearest_bua", "x_3857", "y_3857"]].to_string(index=False))


if __name__ == "__main__":
    main()
