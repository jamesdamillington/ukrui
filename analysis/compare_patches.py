"""Run the Python patch stage on a run's R masks and check it against R.

Builds, from the R masks of a run (masks_base.tif, masks_vegetation.tif,
lcm_tiled.tif): settlement masks for every minimum size, and for each
vegetation composite the patch ids, patch area, enclosure for each island
settlement size, and class-group shares. Each step is timed with its peak
memory. Where the R outputs exist (London SE), each result is compared:
    settlement masks   cells that differ
    patch ids          same patch cells, one-to-one with R ids
    area, enclosure    same NaN cells, maximum absolute difference
    class shares       same patches, maximum absolute difference, matched
                       through the R-to-Python id mapping
Supersedes analysis/benchmark_patches.py, which covered ids and area only.

Needs <derived_dir>/<run>/reference/label_groups.yml (and, to compare
labels, vegetation_patch_labels.csv) from analysis/export_patch_reference.R.

Run from the project root in the ukrui environment:
    python analysis/compare_patches.py london_se_rui_2022
    python analysis/compare_patches.py england_rui_2022 --no-compare

Appends rows (run, step, layer, measure, value) to
outputs/logs/compare_patches.csv (gitignored).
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
import pandas as pd
import yaml

from ukrui.io import check_same_grid, read_bands
from ukrui.patches import (
    patch_area,
    patch_class_shares,
    patch_ids,
    settlement_layer_name,
    settlement_masks,
    vegetation_enclosure,
)

GB = 1024**3


class Log:
    """Collects (step, layer, measure, value) rows, prints and appends them."""

    def __init__(self, path: Path, run: str):
        self.path, self.run = path, run
        self.stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.host = socket.gethostname()

    def add(self, step, layer, measure, value):
        print(f"{step:<12} {layer:<40} {measure:<18} {value}")
        write_header = not self.path.exists()
        with self.path.open("a", newline="") as f:
            writer = csv.writer(f)
            if write_header:
                writer.writerow(["time", "host", "run", "step", "layer", "measure", "value"])
            writer.writerow([self.stamp, self.host, self.run, step, layer, measure, value])

    def timed(self, step, layer, func):
        """Run func(), log its seconds and peak GB allocated, return its result."""
        tracemalloc.start()
        start = time.perf_counter()
        result = func()
        seconds = time.perf_counter() - start
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        self.add(step, layer, "seconds", round(seconds, 2))
        self.add(step, layer, "peak_gb", round(peak / GB, 2))
        return result


def max_diff(py, r):
    """(NaN cells match, maximum absolute difference where both are finite)."""
    both = np.isfinite(py) & np.isfinite(r)
    same_nan = bool(np.array_equal(np.isnan(py), np.isnan(r)))
    diff = float(np.max(np.abs(py[both].astype(np.float64) - r[both]))) if both.any() else 0.0
    return same_nan, diff


def id_mapping(py_ids, n_py, r_ids):
    """Map R patch ids to Python ids, checking they are one-to-one.

    Returns (same patch cells, one-to-one, Series indexed by R id giving
    the Python id).
    """
    r_cells = r_ids > 0
    same_cells = bool(np.array_equal(py_ids > 0, r_cells))
    pairs = pd.DataFrame({"r": r_ids[r_cells], "py": py_ids[r_cells]}).drop_duplicates()
    one_to_one = len(pairs) == n_py == pairs["r"].nunique() == pairs["py"].nunique()
    return same_cells, one_to_one, pairs.set_index("r")["py"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", help="run name, e.g. london_se_rui_2022")
    parser.add_argument("--config", default="config/config.yml")
    parser.add_argument("--no-compare", action="store_true", help="skip the checks against R outputs")
    args = parser.parse_args()

    config = yaml.safe_load(Path(args.config).read_text())
    hood = config["neighbourhood"]
    run_dir = Path(config["paths"]["derived_dir"]) / args.run
    nb_dir = run_dir / "neighbourhood"
    ref_dir = run_dir / "reference"
    compare = not args.no_compare and (nb_dir / "enclosure_vegetation.tif").exists()
    log_dir = Path(config["paths"]["output_dir"]) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log = Log(log_dir / "compare_patches.csv", args.run)

    label_groups = {
        name: list(np.atleast_1d(codes))
        for name, codes in yaml.safe_load((ref_dir / "label_groups.yml").read_text()).items()
    }
    labels_file = ref_dir / "vegetation_patch_labels.csv"
    r_labels = pd.read_csv(labels_file) if compare and labels_file.exists() else None

    base, base_grid = read_bands(nb_dir / "masks_base.tif", ["built", "barrier"])
    vegetation, veg_grid = read_bands(nb_dir / "masks_vegetation.tif")
    lcm, lcm_grid = read_bands(run_dir / "lcm_tiled.tif", ["class"])
    grid = check_same_grid(base_grid, veg_grid, lcm_grid)
    classes = lcm["class"]
    print(f"{args.run}: {grid.width} x {grid.height} cells; compare with R: {compare}")

    settlements = log.timed(
        "settlement", "all sizes",
        lambda: settlement_masks(base["built"], hood["min_settlement_ha"], grid.cell_area_ha, hood["patch_directions"]),
    )
    if compare:
        r_settlements, _ = read_bands(nb_dir / "settlement_masks.tif", list(settlements))
        for name, mask in settlements.items():
            log.add("settlement", name, "cells_differing", int(np.count_nonzero(mask != r_settlements[name])))
        del r_settlements

    for composite, mask in vegetation.items():
        ids, n = log.timed("patch_ids", composite, lambda: patch_ids(mask, hood["patch_directions"]))
        log.add("patch_ids", composite, "n_patches", n)
        area = log.timed("area", composite, lambda: patch_area(ids, n, grid.cell_area_ha))
        enclosures = {}
        for min_ha in hood["island_min_settlement_ha"]:
            layer = f"{composite}__{settlement_layer_name(min_ha)}"
            enclosures[layer] = log.timed(
                "enclosure", layer,
                lambda: vegetation_enclosure(ids, n, settlements[settlement_layer_name(min_ha)], base["barrier"]),
            )
        shares = log.timed("labels", composite, lambda: patch_class_shares(ids, n, classes, label_groups))

        if compare:
            r_ids = read_bands(nb_dir / "patch_ids_vegetation.tif", [composite])[0][composite]
            same_cells, one_to_one, r_to_py = id_mapping(ids, n, r_ids)
            log.add("patch_ids", composite, "same_cells", same_cells)
            log.add("patch_ids", composite, "one_to_one", one_to_one)
            del r_ids

            r_area = read_bands(nb_dir / "patch_area_vegetation.tif", [composite])[0][composite]
            same_nan, diff = max_diff(area, r_area)
            log.add("area", composite, "same_nan", same_nan)
            log.add("area", composite, "max_abs_diff", diff)
            del r_area

            for layer, enclosure in enclosures.items():
                r_enclosure = read_bands(nb_dir / "enclosure_vegetation.tif", [layer])[0][layer]
                same_nan, diff = max_diff(enclosure, r_enclosure)
                log.add("enclosure", layer, "same_nan", same_nan)
                log.add("enclosure", layer, "max_abs_diff", diff)
                del r_enclosure

            if r_labels is not None:
                r_shares = r_labels[r_labels["composite"] == composite].drop(columns="composite")
                r_shares = r_shares.assign(patch_id=r_shares["patch_id"].map(r_to_py))
                joined = shares.merge(r_shares, on="patch_id", suffixes=("", "_r"), validate="one_to_one")
                log.add("labels", composite, "same_patches", len(joined) == len(shares) == len(r_shares))
                diffs = [np.max(np.abs(joined[g] - joined[f"{g}_r"])) for g in label_groups]
                log.add("labels", composite, "max_abs_diff", float(max(diffs)))
        del ids, area, enclosures, shares

    # ru_maxrss is in KB on Linux: the process's peak resident memory overall.
    log.add("total", "process", "peak_rss_gb", round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024**2, 2))


if __name__ == "__main__":
    main()
