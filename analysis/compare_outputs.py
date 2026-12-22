"""Compare a trial run of the Python pipeline with the run's current outputs.

Used to check the Python port against R's outputs (2026-12-14; R's raster
code is tagged r-raster-final), and now to check a code or config change:
set config python.output_suffix to "_py", run snakemake (outputs then sit
beside the current ones), then from the project root:

    python analysis/compare_outputs.py [--run london_se_rui_2022]

Trial files carry the suffix; the reference is the file of the same name
without it (a .vrt, or a .tif as R wrote). Writes to
<derived_dir>/<run>/comparison/:
    rasters.csv      one row per band: NaN/Inf counts and mismatches, max
                     difference, cells differing (patch ids: patch counts,
                     same cells, one-to-one)
    thresholds.csv   cells changing side of each reach (surface) or
                     spotting (straight) distance
    tables.csv       zone composition and patch labels, rows matched by key
    diff_<file>__<band>.tif  for each band that differs: trial - reference,
                     NaN where they agree, 1e6 where NaN/Inf status differs.
                     Open in QGIS beside the two layers.
Reference surface distances beyond max_surface_distance_m count as Inf, as
the pipeline codes them (R's were uncapped). Set output_suffix back to ""
afterwards and delete the trial files.
"""

import argparse
from pathlib import Path

import pandas as pd

from ukrui.compare import compare_band, compare_tables, difference_layer, match_patch_ids, threshold_flips
from ukrui.config import load_run_config
from ukrui.io import read_bands, read_grid, write_bands
from ukrui.outputs import git_commit, provenance_tags


def band_names(path):
    import rasterio

    with rasterio.open(path) as src:
        return list(src.descriptions)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    suffix = cfg["python"].get("output_suffix", "")
    if not suffix:
        raise SystemExit("output_suffix is empty: set it (e.g. _py) for a trial run to compare with.")
    nb = cfg["neighbourhood"]
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    nb_dir = run_dir / "neighbourhood"
    out_dir = run_dir / "comparison"
    out_dir.mkdir(exist_ok=True)
    tags = provenance_tags(cfg["run_name"], git_commit("."))

    # Trial output -> reference file with the same name, without the suffix.
    pairs = [(run_dir / f"lcm_tiled{suffix}.tif", run_dir / "lcm_tiled.tif")]
    for vrt in sorted(nb_dir.glob(f"*{suffix}.vrt")):
        reference = nb_dir / vrt.name.removesuffix(suffix + ".vrt")
        vrt_ref, tif_ref = reference.with_suffix(".vrt"), reference.with_suffix(".tif")
        pairs.append((vrt, vrt_ref if vrt_ref.exists() else tif_ref))

    raster_rows, threshold_rows, id_maps = [], [], {}
    for new_path, ref_path in pairs:
        file = ref_path.stem
        if not ref_path.exists():
            raster_rows.append({"file": file, "status": "no reference file"})
            print(f"{file}: no reference file, skipped")
            continue
        if read_grid(new_path) != read_grid(ref_path) or band_names(new_path) != band_names(ref_path):
            raster_rows.append({"file": file, "status": "grid or bands differ"})
            print(f"{file}: grid or band names differ from the reference")
            continue
        surface = file.startswith("surface_distance")
        cap = nb["max_surface_distance_m"] if surface else None
        for band in band_names(ref_path):
            # One band at a time: England bands are ~2.5 GB each as float32.
            new = read_bands(new_path, [band])[0][band]
            ref = read_bands(ref_path, [band])[0][band]
            row = {"file": file, "band": band, "status": "compared"}
            if file.startswith("patch_ids"):
                measures, id_maps[band] = match_patch_ids(new, ref)
                row.update(measures)
                differs = not measures["one_to_one"]
            else:
                row.update(compare_band(new, ref, cap=cap))
                differs = row["n_diff"] > 0 or row["na_mismatch"] > 0 or row["inf_mismatch"] > 0
                if differs:
                    diff_path = out_dir / f"diff_{file}__{band}.tif"
                    write_bands(diff_path, {f"{band} (py - R)": difference_layer(new, ref, cap=cap)},
                                read_grid(ref_path), "float32", None, tags=tags)
                    row["diff_file"] = diff_path.name
            if surface or file.startswith("straight_distance"):
                thresholds = nb["reach_distance_m"] if surface else nb["spotting_distance_m"]
                flips = threshold_flips(new, ref, thresholds, cap=cap)
                threshold_rows.append(flips.assign(file=file, band=band))
            row["differs"] = differs
            raster_rows.append(row)
            print(f"{file} / {band}: {'DIFFERS' if differs else 'same'}")

    table_rows = []
    # Zone tables of the primary zone set (outputs/<run>/zones/<set>/ since 2026-12-22).
    primary = cfg["primary_zone_set"]
    zone_id = cfg["zone_sets"][primary]["id_name"]
    out_tables = Path(cfg["output_dir"]) / cfg["run_name"] / "zones" / primary
    new_zc, ref_zc = out_tables / f"zone_composition{suffix}.csv", out_tables / "zone_composition.csv"
    if new_zc.exists() and ref_zc.exists():
        table_rows.append({"table": "zone_composition",
                           **compare_tables(pd.read_csv(new_zc), pd.read_csv(ref_zc), [zone_id])})

    # Patch ids are arbitrary: translate the reference's to the trial's via
    # the id maps.
    new_labels = nb_dir / f"vegetation_patch_labels{suffix}.csv"
    ref_labels = nb_dir / "vegetation_patch_labels.csv"
    if new_labels.exists() and ref_labels.exists() and id_maps:
        ref = pd.read_csv(ref_labels)
        ref["patch_id"] = [id_maps[c].get(i) if c in id_maps else None for c, i in zip(ref["composite"], ref["patch_id"])]
        table_rows.append({"table": "vegetation_patch_labels",
                           **compare_tables(pd.read_csv(new_labels), ref, ["composite", "patch_id"])})
    else:
        table_rows.append({"table": "vegetation_patch_labels", "same_keys": None,
                           "note": f"no reference at {ref_labels}"})

    pd.DataFrame(raster_rows).to_csv(out_dir / "rasters.csv", index=False)
    if threshold_rows:
        pd.concat(threshold_rows)[["file", "band", *threshold_rows[0].columns.drop(["file", "band"])]].to_csv(
            out_dir / "thresholds.csv", index=False)
    pd.DataFrame(table_rows).to_csv(out_dir / "tables.csv", index=False)
    print(pd.DataFrame(table_rows).to_string(index=False))
    print(f"Written to {out_dir}")


if __name__ == "__main__":
    main()
