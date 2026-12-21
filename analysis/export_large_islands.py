"""Write the large enclosed vegetation patches of one composite to a GeoTIFF.

Exploratory (2026-12-21), for checking and discussing the maximum island
size (config max_island_ha) with colleagues: which large vegetation patches
pass the island test (config neighbourhood: island: default enclosure and
floor, patches joined across major roads tested as groups: ukrui.islands)
when there is no maximum size. Run from the project root after snakemake:

    python analysis/export_large_islands.py [--run england_rui_2022]
        [--composite veg_all] [--min-ha 1000]

Writes to <derived_dir>/<run>/exploration/:
    large_islands__<composite>__min<min>ha.tif   vegetation patch id in each
        cell of a selected patch, 0 elsewhere (NoData)
and <output_dir>/<run>/large_islands__<composite>__min<min>ha.csv: patch id,
area (ha), whether it passes the default maximum, and a point inside each
patch (the patch cell nearest its centroid) in British National Grid and
EPSG:3857, for finding it in QGIS.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy import ndimage

from ukrui.config import load_run_config
from ukrui.io import read_bands, write_bands
from ukrui.islands import island_patch_ids
from ukrui.outputs import git_commit, provenance_tags


def inside_points(patches: np.ndarray, ids: list[int]) -> dict[int, tuple[int, int]]:
    """Row and column of the cell of each patch nearest the patch centroid.

    A centroid can fall outside a curved patch, so the nearest patch cell is
    used instead: it always lies in the patch.
    """
    # Relabel the selected patches 1..n so find_objects returns one slice each.
    compact = np.zeros(patches.shape, dtype=np.int32)
    for k, pid in enumerate(ids, start=1):
        compact[patches == pid] = k
    points = {}
    for k, (pid, box) in enumerate(zip(ids, ndimage.find_objects(compact)), start=1):
        cells = compact[box] == k
        r, c = ndimage.center_of_mass(cells)
        rows, cols = np.nonzero(cells)
        nearest = np.argmin((rows - r) ** 2 + (cols - c) ** 2)
        points[pid] = (rows[nearest] + box[0].start, cols[nearest] + box[1].start)
    return points


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    parser.add_argument("--composite", default="veg_all", help="vegetation composite")
    parser.add_argument("--min-ha", type=float, default=1000, help="smallest patch area to keep, in ha")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    nb = cfg["neighbourhood"]
    island = nb["island"]["default"]
    layers = Path(cfg["derived_dir"]) / cfg["run_name"] / "neighbourhood"

    sides = pd.read_csv(layers / "vegetation_patch_sides.csv")
    road_pairs = pd.read_csv(layers / "vegetation_patch_road_pairs.csv")
    settlement_ha = nb["island_min_settlement_ha"][0]
    # The island test with no maximum size, then the size floor for this export.
    ids = island_patch_ids(sides, road_pairs, args.composite, settlement_ha,
                           island["enclosure_min"], island["floor_min"], np.inf)
    area = (sides[(sides.composite == args.composite) & (sides.min_settlement_ha == settlement_ha)]
            .set_index("patch_id").area_ha.loc[ids])
    area = area[area >= args.min_ha].sort_values(ascending=False)
    selected = [int(pid) for pid in area.index]

    bands, grid = read_bands(layers / "patch_ids_vegetation.vrt", [args.composite])
    patches = bands[args.composite]
    out = np.where(np.isin(patches, selected), patches, 0).astype(np.int32)
    del bands, patches  # England: 2.5 GB each

    name = f"large_islands__{args.composite}__min{args.min_ha:g}ha"
    tif = Path(cfg["derived_dir"]) / cfg["run_name"] / "exploration" / f"{name}.tif"
    write_bands(tif, {"patch_id": out}, grid, "int32", 0, provenance_tags(cfg["run_name"], git_commit(".")))

    transform = grid.transform
    to_3857 = Transformer.from_crs(grid.crs, 3857, always_xy=True)
    rows = []
    for pid, (row, col) in inside_points(out, selected).items():
        x, y = transform * (col + 0.5, row + 0.5)
        x3857, y3857 = to_3857.transform(x, y)
        rows.append({"patch_id": pid, "area_ha": round(area[pid], 1),
                     "passes_default_max": area[pid] <= island["max_ha"],
                     "x_bng": round(x), "y_bng": round(y),
                     "x_3857": round(x3857), "y_3857": round(y3857)})
    table = pd.DataFrame(rows)
    csv = Path(cfg["output_dir"]) / cfg["run_name"] / f"{name}.csv"
    csv.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(csv, index=False)
    print(table.to_string(index=False))
    print(f"Wrote {tif}\nWrote {csv}")


if __name__ == "__main__":
    main()
