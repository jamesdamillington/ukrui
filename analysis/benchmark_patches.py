"""Benchmark Python patch labelling against the R pipeline (2026-12-14).

For each vegetation composite of a run, labels patches with ukrui.patches
(scipy.ndimage.label + bincount area) and records time and peak memory per
step. Where the R outputs exist for the run (patch_ids_vegetation.tif and
patch_area_vegetation.tif), also checks that Python finds the same patches:
the same patch cells, a one-to-one match between R and Python ids, and the
same areas.

R reference figures, from the targets logs on the local workstation:
london_se_rui_2022 vegetation_patch_id_file 43.6 s for three layers
(2026-12-14); england_rui_2022 killed at 64 GB on the first layer.

Run from the project root in the ukrui environment:
    python analysis/benchmark_patches.py london_se_rui_2022
    python analysis/benchmark_patches.py england_rui_2022 --no-compare

Appends one row per composite to outputs/logs/benchmark_patches.csv
(gitignored, so results stay on the machine).
"""

import argparse
import csv
import resource
import socket
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio
import yaml

from ukrui.patches import patch_area, patch_ids

GB = 1024**3

# Every row has every column, so rows with and without the R comparison
# share one header; columns a row lacks are left empty.
COLUMNS = [
    "time", "host", "run", "composite", "cells", "n_patches",
    "read_s", "label_s", "area_s", "read_gb", "label_gb", "area_gb",
    "same_cells", "one_to_one", "n_patches_r", "same_nan", "max_area_diff_ha",
]


def timed(step):
    """Run step() and return (result, seconds, peak GB allocated during it).

    tracemalloc sees numpy's array allocations, so the peak covers the arrays
    the step creates, not memory already held (e.g. the input mask).
    """
    tracemalloc.start()
    start = time.perf_counter()
    result = step()
    seconds = time.perf_counter() - start
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return result, seconds, peak / GB


def compare_with_r(py_ids, n_py, py_area, r_ids, r_area):
    """Check Python patches against R's for one composite.

    Ids are arbitrary in both, so patches match if the same cells are patch
    cells and every (R id, Python id) pair occurs once per patch: as many
    distinct pairs as patches in each.
    """
    py_cells = py_ids > 0
    r_cells = r_ids > 0
    same_cells = bool(np.array_equal(py_cells, r_cells))

    pairs = r_ids[r_cells].astype(np.int64) * (n_py + 1) + py_ids[r_cells]
    n_pairs = np.unique(pairs).size
    n_r = np.unique(r_ids[r_cells]).size
    one_to_one = n_pairs == n_py == n_r

    both = np.isfinite(py_area) & np.isfinite(r_area)
    same_nan = bool(np.array_equal(np.isnan(py_area), np.isnan(r_area)))
    max_area_diff = float(np.max(np.abs(py_area[both] - r_area[both]))) if both.any() else 0.0
    return {
        "same_cells": same_cells,
        "one_to_one": one_to_one,
        "n_patches_r": n_r,
        "same_nan": same_nan,
        "max_area_diff_ha": max_area_diff,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", help="run name, e.g. london_se_rui_2022")
    parser.add_argument("--config", default="config/config.yml")
    parser.add_argument("--no-compare", action="store_true", help="skip the check against R outputs")
    args = parser.parse_args()

    config = yaml.safe_load(Path(args.config).read_text())
    directions = config["neighbourhood"]["patch_directions"]
    neighbourhood_dir = Path(config["paths"]["derived_dir"]) / args.run / "neighbourhood"
    mask_file = neighbourhood_dir / "masks_vegetation.tif"
    r_ids_file = neighbourhood_dir / "patch_ids_vegetation.tif"
    r_area_file = neighbourhood_dir / "patch_area_vegetation.tif"
    compare = not args.no_compare and r_ids_file.exists() and r_area_file.exists()

    log_file = Path(config["paths"]["output_dir"]) / "logs" / "benchmark_patches.csv"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with rasterio.open(mask_file) as src:
        cell_area_ha = abs(src.res[0] * src.res[1]) / 10_000
        composites = list(src.descriptions)
        n_cells = src.width * src.height
        print(f"{args.run}: {src.width} x {src.height} cells, {cell_area_ha} ha each, "
              f"{directions}-direction patches, compare with R: {compare}")

        for band, composite in enumerate(composites, start=1):
            mask, read_s, read_gb = timed(lambda: src.read(band))
            (ids, n), label_s, label_gb = timed(lambda: patch_ids(mask, directions))
            area, area_s, area_gb = timed(lambda: patch_area(ids, n, cell_area_ha))

            row = {
                "time": stamp, "host": socket.gethostname(), "run": args.run,
                "composite": composite, "cells": n_cells, "n_patches": n,
                "read_s": round(read_s, 2), "label_s": round(label_s, 2), "area_s": round(area_s, 2),
                "read_gb": round(read_gb, 2), "label_gb": round(label_gb, 2), "area_gb": round(area_gb, 2),
            }
            if compare:
                with rasterio.open(r_ids_file) as r_ids_src, rasterio.open(r_area_file) as r_area_src:
                    # Match R bands by name, not position.
                    r_band = list(r_ids_src.descriptions).index(composite) + 1
                    if list(r_area_src.descriptions).index(composite) + 1 != r_band:
                        raise ValueError("R id and area files order composites differently")
                    row |= compare_with_r(ids, n, area, r_ids_src.read(r_band), r_area_src.read(r_band))
            print(row)

            write_header = not log_file.exists()
            with log_file.open("a", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=COLUMNS, restval="")
                if write_header:
                    writer.writeheader()
                writer.writerow(row)
            del mask, ids, area

    # ru_maxrss is in KB on Linux: the process's peak resident memory overall.
    peak_gb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024**2
    print(f"Peak resident memory for the whole run: {peak_gb:.2f} GB")


if __name__ == "__main__":
    main()
