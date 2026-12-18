"""Map the edge ratio, the candidate intermix measure, for checking in QGIS.

Exploratory (2026-12-16): looks at whether the ratio (src/ukrui/edge_ratio.py)
picks out places that look like intermix, before any rule or pipeline layer
is built on it. Run after snakemake, from the project root:

    python analysis/map_edge_ratio.py [--run london_se_rui_2022] [--settlement-ha 0.4]

Writes to <derived_dir>/<run>/exploration/:
    edge_ratio__settlement_<size>ha__<composite>__r<radius>m.tif
        one single-band file per composite and radius, each with its own
        style (QGIS loses the classes when switching band in one file)
and to <output_dir>/<run>/:
    edge_ratio_by_settlement_size__settlement_<size>ha.csv
        near-vegetation settlement cells (within 100 m, straight line) by the
        size of their settlement: quartiles of the ratio, the share of cells
        with at least 50% vegetation in the window, and the share that also
        have a ratio of at least 1.5. The 1.5 is a placeholder, not a
        proposed threshold.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import ndimage

from ukrui.config import load_run_config
from ukrui.edge_ratio import edge_ratio
from ukrui.io import check_same_grid, copy_style, read_bands, write_bands
from ukrui.outputs import git_commit, provenance_tags

NEAR_M = 100
SHARE_MIN = 0.5
RATIO_MIN = 1.5  # placeholder
SIZE_BREAKS_HA = [0, 5, 20, 100, np.inf]
SIZE_LABELS = ["<5 ha", "5-20 ha", "20-100 ha", ">=100 ha"]


def settlement_size_class(settlement, cell_area_ha):
    """Index into SIZE_LABELS for each settlement cell, -1 elsewhere
    (settlements are 8-neighbour patches, as in the pipeline)."""
    ids, _ = ndimage.label(settlement == 1, structure=np.ones((3, 3)))
    area_ha = np.bincount(ids.ravel()) * cell_area_ha
    classes = np.digitize(area_ha, SIZE_BREAKS_HA) - 1
    classes[0] = -1  # id 0 is everything that is not settlement
    return classes.astype(np.int8)[ids]  # 1 byte per cell: England has 618M


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    parser.add_argument("--settlement-ha", type=float, default=0.4, help="minimum settlement size (default 0.4)")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    radii = cfg["neighbourhood"]["focal_radius_m"]
    # Every vegetation composite (veg_seminatural added 2026-12-18, so that
    # classic interface can take intermix out for all three).
    composites = cfg["neighbourhood"]["vegetation_composites"]
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    layers = run_dir / "neighbourhood"
    size_name = f"settlement_{args.settlement_ha:g}ha"

    settlement_bands, grid = read_bands(layers / "settlement_masks.vrt", [size_name])
    vegetation_bands, vegetation_grid = read_bands(layers / "masks_vegetation.vrt", composites)
    check_same_grid(grid, vegetation_grid)
    settlement = settlement_bands[size_name]
    cell = abs(grid.transform.a)
    size_class = settlement_size_class(settlement, cell**2 / 10_000)

    tags = provenance_tags(cfg["run_name"], git_commit("."))
    rows = []
    for composite in composites:
        vegetation = vegetation_bands[composite]
        near = (settlement == 1) & (ndimage.distance_transform_edt(vegetation != 1, sampling=cell) <= NEAR_M)
        for radius, ratio in edge_ratio(settlement, vegetation, radii, cell).items():
            name = f"{composite}__{radius}"
            # Written as it is made, so England never holds them all at once.
            path = write_bands(
                run_dir / "exploration" / f"edge_ratio__{size_name}__{name}.tif", {name: ratio}, grid, "float32", None, tags
            )
            copy_style(Path(cfg["python"]["style_dir"]) / "edge_ratio.qml", path)
            print(f"Wrote {path}")
            share = read_bands(layers / "focal_share.vrt", [name])[0][name]
            for index, label in enumerate(SIZE_LABELS):
                cells = near & (size_class == index)
                high_share = share[cells] >= SHARE_MIN
                q25, median, q75 = np.nanquantile(ratio[cells], [0.25, 0.5, 0.75])
                rows.append({
                    "composite": composite, "radius": radius, "settlement_size": label,
                    "near_area_ha": round(cells.sum() * cell**2 / 10_000),
                    "ratio_q25": q25, "ratio_median": median, "ratio_q75": q75,
                    "share_50pct": high_share.mean(),
                    "share_50pct_and_ratio_1.5": (high_share & (ratio[cells] >= RATIO_MIN)).mean(),
                })

    table = pd.DataFrame(rows).round(3)
    table_path = Path(cfg["output_dir"]) / cfg["run_name"] / f"edge_ratio_by_settlement_size__{size_name}.csv"
    table_path.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(table_path, index=False)
    print(table.to_string(index=False))
    print(f"\nWrote {table_path}")


if __name__ == "__main__":
    main()
