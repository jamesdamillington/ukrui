"""Move a run's existing zone outputs to the zone-set layout (2026-12-22).

Zone tables moved from outputs/<run>/ to outputs/<run>/zones/<set>/ when
zone sets were added, and zones.gpkg to zones/<set>.gpkg. Moving the
existing files (all built for LSOAs, the primary zone set) saves rebuilding
them: on England zone_edge and zone_classic alone take about 36 GB a job.
The island-sets CSVs move beside the level codes, as they do not depend on
zones. Run once per run and machine, from the project root:

    python analysis/move_to_zone_sets.py [--run england_rui_2022]           # list the moves
    python analysis/move_to_zone_sets.py [--run england_rui_2022] --apply   # make them

then check with a Snakemake dry run that nothing for the primary set
reruns. Files are moved with their modification times, so Snakemake sees
them as up to date. Nothing is overwritten: a move whose target exists
stops the script before any file is moved.
"""

import argparse
import shutil
from pathlib import Path

from ukrui.config import load_run_config

# Zone tables written by the pipeline before zone sets (Snakefile, 2026-12-21).
ZONE_TABLES = ["zone_composition", "zone_patch_area", "zone_edge", "zone_settlement_area", "zone_classic_levels"]


def planned_moves(cfg: dict) -> list[tuple[Path, Path]]:
    """(old, new) paths of the run's files that exist at their old paths."""
    if cfg["python"].get("output_suffix", ""):
        raise ValueError("Set python.output_suffix to \"\" first: this moves the run's own outputs only.")
    derived = Path(cfg["derived_dir"]) / cfg["run_name"]
    outputs = Path(cfg["output_dir"]) / cfg["run_name"]
    primary = cfg["primary_zone_set"]
    zone_dir = outputs / "zones" / primary
    codes_dir = derived / "neighbourhood" / "layers" / "level_codes"

    moves = [(derived / "zones.gpkg", derived / "zones" / f"{primary}.gpkg")]
    moves += [(outputs / f"{name}.csv", zone_dir / f"{name}.csv") for name in ZONE_TABLES]
    old_levels = outputs / "level_table"
    for composite in cfg["neighbourhood"]["vegetation_composites"]:
        moves.append((old_levels / f"{composite}.parquet", zone_dir / "level_table" / f"{composite}.parquet"))
        moves.append((old_levels / f"{composite}__island_sets.csv", codes_dir / f"{composite}__island_sets.csv"))
    return [(old, new) for old, new in moves if old.exists()]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", default=None, help="run name in config/config.yml (default: its default run)")
    parser.add_argument("--config", type=Path, default=Path("config/config.yml"))
    parser.add_argument("--apply", action="store_true", help="make the moves (default: only list them)")
    args = parser.parse_args()

    cfg = load_run_config(args.config, args.run)
    moves = planned_moves(cfg)
    if not moves:
        print("Nothing to move: no file at an old path.")
        return
    taken = [new for _, new in moves if new.exists()]
    if taken:
        raise FileExistsError(f"Targets exist already, nothing moved: {', '.join(map(str, taken))}")
    for old, new in moves:
        print(f"{old} -> {new}")
        if args.apply:
            new.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(old, new)  # a rename on one file system: keeps the modification time
    if args.apply:
        old_levels = Path(cfg["output_dir"]) / cfg["run_name"] / "level_table"
        if old_levels.is_dir() and not any(old_levels.iterdir()):
            old_levels.rmdir()
        print(f"Moved {len(moves)} files.")
    else:
        print(f"{len(moves)} files to move; rerun with --apply to move them.")


if __name__ == "__main__":
    main()
