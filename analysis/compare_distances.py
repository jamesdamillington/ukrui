"""Run the Python distance layers on a run's R masks and check them against R.

Builds, from the R masks of a run (masks_base.tif, masks_vegetation.tif,
masks_ember.tif): capped surface distance to each vegetation composite and
straight-line distance to each ember set. Each layer is timed with its peak
memory. Where the R outputs exist (London SE), each is compared with R's
surface_distance_vegetation.tif (uncapped) and straight_distance_ember.tif:
    same NaN cells (NoData), and Inf where R is Inf or beyond the cap
    maximum absolute difference on finite cells (R surface distances only
        where R is within the cap)
    cells that change sides of each reach threshold (reach_distance_m for
        surface, spotting_distance_m for straight), the check that matters
        for the sweep (as analysis/check_threshold_flips.R)
Surface distances should match R exactly. Straight distances do not:
terra::distance overestimates about 0.07% of cells by up to 6.8 m on
London SE (2026-12-14; scipy's transform matched a brute-force check), so
small differences and a few threshold flips are expected there.

Run from the project root in the ukrui environment:
    python analysis/compare_distances.py london_se_rui_2022
    python analysis/compare_distances.py england_rui_2022 --no-compare

Appends rows to outputs/logs/compare_distances.csv (gitignored).
"""

import argparse
import resource
from pathlib import Path

import numpy as np
import yaml

from ukrui.distances import straight_distance, surface_distance
from ukrui.io import check_same_grid, read_bands
from ukrui.runlog import RunLog


def compare_layer(log, step, layer, py, r, thresholds, cap=None):
    """Log how one Python distance layer differs from R's.

    With a cap, R cells beyond it are expected to be Inf in Python and are
    left out of the difference.
    """
    r_inf = np.isinf(r) if cap is None else np.isinf(r) | (r > cap)
    log.add(step, layer, "same_nan", bool(np.array_equal(np.isnan(py), np.isnan(r))))
    log.add(step, layer, "same_inf", bool(np.array_equal(np.isinf(py), r_inf)))
    both = np.isfinite(py) & ~r_inf & np.isfinite(r)
    diff = np.abs(py[both].astype(np.float64) - r[both]) if both.any() else np.zeros(1)
    log.add(step, layer, "max_abs_diff_m", float(diff.max()))
    for threshold in thresholds:
        # NaN compares False on both sides, so NoData never counts as a flip.
        flips = np.count_nonzero((py <= threshold) != (r <= threshold))
        log.add(step, layer, f"flips_at_{threshold:g}m", int(flips))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", help="run name, e.g. london_se_rui_2022")
    parser.add_argument("--config", default="config/config.yml")
    parser.add_argument("--no-compare", action="store_true", help="skip the checks against R outputs")
    args = parser.parse_args()

    config = yaml.safe_load(Path(args.config).read_text())
    hood = config["neighbourhood"]
    cap = float(hood["max_surface_distance_m"])
    nb_dir = Path(config["paths"]["derived_dir"]) / args.run / "neighbourhood"
    # Each layer type is compared when its R file exists (the England run,
    # for example, stopped after the surface distances).
    r_surface_file = nb_dir / "surface_distance_vegetation.tif"
    r_straight_file = nb_dir / "straight_distance_ember.tif"
    compare_surface = not args.no_compare and r_surface_file.exists()
    compare_straight = not args.no_compare and r_straight_file.exists()
    log = RunLog(Path(config["paths"]["output_dir"]) / "logs" / "compare_distances.csv", args.run)

    base, base_grid = read_bands(nb_dir / "masks_base.tif", ["barrier"])
    vegetation, veg_grid = read_bands(nb_dir / "masks_vegetation.tif")
    ember, ember_grid = read_bands(nb_dir / "masks_ember.tif")
    grid = check_same_grid(base_grid, veg_grid, ember_grid)
    cell_size = grid.transform.a
    if cell_size != -grid.transform.e:
        raise ValueError("Distances assume square cells.")
    print(f"{args.run}: {grid.width} x {grid.height} cells; cap {cap:g} m; "
          f"compare with R: surface {compare_surface}, straight {compare_straight}")

    for composite, mask in vegetation.items():
        surface = log.timed("surface", composite, lambda: surface_distance(mask, base["barrier"], cell_size, cap))
        if compare_surface:
            r = read_bands(r_surface_file, [composite])[0][composite]
            compare_layer(log, "surface", composite, surface, r, hood["reach_distance_m"], cap)
            del r
        del surface

    for ember_set, mask in ember.items():
        straight = log.timed("straight", ember_set, lambda: straight_distance(mask, cell_size))
        if compare_straight:
            r = read_bands(r_straight_file, [ember_set])[0][ember_set]
            compare_layer(log, "straight", ember_set, straight, r, hood["spotting_distance_m"])
            del r
        del straight

    # ru_maxrss is in KB on Linux: the process's peak resident memory overall.
    log.add("total", "process", "peak_rss_gb", round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024**2, 2))


if __name__ == "__main__":
    main()
