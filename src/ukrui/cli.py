"""Command line for the pipeline steps, so each Snakemake rule runs its step
in its own Python process (decided 2026-12-14): memory is freed after each
job, one failure does not stop the others, and cluster executors can run
any rule as a job.

    python -m ukrui.cli mask --lcm lcm_tiled_py.tif --codes 20 21 \\
        --layer built --output layers/masks_base/built_py.tif \\
        --run london_se_rui_2022 --commit abc123

Each subcommand maps its options onto one function in ukrui.pipeline.
Raster-writing steps take --run and --commit for the provenance tags.
"""

import argparse
import json
import sys
from pathlib import Path

from ukrui import pipeline
from ukrui.levels import LevelSpec
from ukrui.outputs import provenance_tags


def _layer(text: str) -> tuple[str, str]:
    """NAME=PATH, as used by stack."""
    name, sep, path = text.partition("=")
    if not sep or not name or not path:
        raise argparse.ArgumentTypeError(f"expected NAME=PATH, got {text!r}")
    return name, path


def _group(text: str) -> tuple[str, list[int]]:
    """NAME=CODE,CODE,..., as used by labels and composition, e.g. heath_bog=9,10,11."""
    name, codes = _layer(text)
    try:
        return name, [int(code) for code in codes.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected NAME=CODE,CODE,..., got {text!r}") from None


def _water(args) -> dict:
    """Water bridging options of the settlement commands, as step arguments."""
    return {"water_path": args.water, "water_bridge_m": args.water_bridge_m}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m ukrui.cli", description="Run one pipeline step.")
    steps = parser.add_subparsers(dest="step", required=True)

    def step(name, help_text, tagged=True):
        sub = steps.add_parser(name, help=help_text)
        sub.add_argument("--output", type=Path, required=True)
        if tagged:
            sub.add_argument("--run", required=True, help="config run name, for the provenance tags")
            sub.add_argument("--commit", required=True, help="git commit, for the provenance tags")
        return sub

    sub = step("study-area", "dissolve and buffer the study area", tagged=False)
    sub.add_argument("--boundaries", type=Path, required=True)
    sub.add_argument("--buffer-m", type=float, required=True)

    sub = step("clip", "clip the source LCM to the buffered study area")
    sub.add_argument("--lcm", type=Path, required=True)
    sub.add_argument("--study-area", type=Path, required=True)
    sub.add_argument("--style-reference", type=Path)

    sub = step("zones", "select zones in the study area", tagged=False)
    sub.add_argument("--zones", type=Path, required=True)
    sub.add_argument("--id-field", required=True)
    sub.add_argument("--id-name", required=True)
    sub.add_argument("--study-area", type=Path, required=True)

    sub = step("square-zones", "BNG squares as zones, clipped to the study area", tagged=False)
    sub.add_argument("--study-area", type=Path, required=True)
    sub.add_argument("--size-m", type=int, required=True, help="square side in metres (e.g. 1000, 500)")
    sub.add_argument("--id-name", required=True, help="name of the grid reference column (e.g. bng_ref)")
    sub.add_argument("--lcm", type=Path, required=True, help="the run's LCM raster, to check squares hold whole cells")

    sub = step("mask", "one class mask")
    sub.add_argument("--lcm", type=Path, required=True)
    sub.add_argument("--codes", type=int, nargs="+", required=True)
    sub.add_argument("--layer", required=True)
    sub.add_argument("--road-lines", type=Path, help="barrier road lines (road-lines step)")
    sub.add_argument("--road-lines-as", choices=["in", "out"],
                     help="road-line cells set in the mask (barrier) or out of it (vegetation)")

    sub = step("stack", "stack single-layer files into a VRT")
    sub.add_argument("--layers", type=_layer, nargs="+", required=True, metavar="NAME=PATH")
    sub.add_argument("--style-reference", type=Path, required=True)

    sub = step("composition", "zone composition table", tagged=False)
    sub.add_argument("--lcm", type=Path, required=True)
    sub.add_argument("--zones", type=Path, required=True)
    sub.add_argument("--id-field", required=True)
    sub.add_argument("--codes", type=int, nargs="+", required=True, help="every class code of the scheme")
    sub.add_argument("--groups", type=_group, nargs="+", required=True, metavar="NAME=CODE,CODE")
    sub.add_argument("--composites", type=_group, nargs="+", required=True, metavar="NAME=CODE,CODE")

    sub = step("surface-distance", "surface-spread distance to one mask, around barriers")
    sub.add_argument("--target", type=Path, required=True)
    sub.add_argument("--barrier", type=Path, required=True)
    sub.add_argument("--max-distance-m", type=float, required=True)
    # --nodata-barrier / --no-nodata-barrier (config nodata_barrier).
    sub.add_argument("--nodata-barrier", action=argparse.BooleanOptionalAction, required=True)
    # --block-barrier-corners / --no-block-barrier-corners (config block_barrier_corners).
    sub.add_argument("--block-barrier-corners", action=argparse.BooleanOptionalAction, required=True)
    sub.add_argument("--layer", required=True)

    sub = step("surface-nearest", "index of the nearest cell of one mask by surface distance, around barriers")
    sub.add_argument("--target", type=Path, required=True)
    sub.add_argument("--barrier", type=Path, required=True)
    sub.add_argument("--max-distance-m", type=float, required=True)
    sub.add_argument("--nodata-barrier", action=argparse.BooleanOptionalAction, required=True)
    sub.add_argument("--block-barrier-corners", action=argparse.BooleanOptionalAction, required=True)
    sub.add_argument("--layer", required=True)

    sub = step("large-patch-distance", "surface-spread distance to vegetation patches of at least --min-ha")
    sub.add_argument("--vegetation", type=Path, required=True)
    sub.add_argument("--patch-area", type=Path, required=True)
    sub.add_argument("--barrier", type=Path, required=True)
    sub.add_argument("--min-ha", type=float, required=True)
    sub.add_argument("--max-distance-m", type=float, required=True)
    sub.add_argument("--nodata-barrier", action=argparse.BooleanOptionalAction, required=True)
    sub.add_argument("--block-barrier-corners", action=argparse.BooleanOptionalAction, required=True)
    sub.add_argument("--layer", required=True)

    sub = step("island-distance", "surface-spread distance to the interface island patches of one parameter set")
    sub.add_argument("--vegetation", type=Path, required=True)
    sub.add_argument("--patch-ids", type=Path, required=True)
    sub.add_argument("--sides", type=Path, required=True, help="island table (vegetation_patch_sides.csv)")
    sub.add_argument("--road-pairs", type=Path, help="road pair table; omit for no groups across roads")
    sub.add_argument("--barrier", type=Path, required=True)
    sub.add_argument("--composite", required=True)
    sub.add_argument("--settlement-ha", type=float, required=True, help="enclosing settlement size")
    sub.add_argument("--enclosure-min", type=float, required=True)
    sub.add_argument("--floor-min", type=float, required=True)
    sub.add_argument("--max-ha", type=float, required=True)
    sub.add_argument("--max-distance-m", type=float, required=True)
    sub.add_argument("--nodata-barrier", action=argparse.BooleanOptionalAction, required=True)
    sub.add_argument("--block-barrier-corners", action=argparse.BooleanOptionalAction, required=True)
    sub.add_argument("--layer", required=True)

    sub = step("straight-distance", "straight-line distance to one mask")
    sub.add_argument("--target", type=Path, required=True)
    sub.add_argument("--layer", required=True)

    sub = step("focal-share", "share of one mask's set in a circular window around each cell")
    sub.add_argument("--mask", type=Path, required=True)
    sub.add_argument("--radius-m", type=float, required=True)
    sub.add_argument("--layer", required=True)

    sub = step("focal-valid-fraction", "valid fraction of a circular window around each cell")
    sub.add_argument("--mask", type=Path, required=True, help="any mask from the LCM raster (all share its NoData)")
    sub.add_argument("--radius-m", type=float, required=True)
    sub.add_argument("--layer", required=True)

    sub = step("roads", "split LCM built land into settlement built land and major road (--output is built)")
    sub.add_argument("--built", type=Path, required=True, help="LCM built mask")
    sub.add_argument("--tiles-dir", type=Path, required=True, help="folder of OS Open Roads RoadLink tiles")
    sub.add_argument("--tile-pattern", default="*_RoadLink.shp")
    sub.add_argument("--selection", type=json.loads, required=True,
                     help='JSON: road class -> list of formOfWay values or null, e.g. {"Motorway": null}')
    sub.add_argument("--footprint-half-width-m", type=float, required=True)
    sub.add_argument("--closing-radius-m", type=float, required=True)
    sub.add_argument("--ribbon-distance-m", type=float, required=True)
    sub.add_argument("--ribbon-share", type=float, required=True)
    sub.add_argument("--road-output", type=Path, required=True)

    sub = step("road-lines", "barrier road lines on the grid of a reference mask")
    sub.add_argument("--reference", type=Path, required=True, help="any mask on the run's grid, for NoData")
    sub.add_argument("--tiles-dir", type=Path, required=True, help="folder of OS Open Roads RoadLink tiles")
    sub.add_argument("--tile-pattern", default="*_RoadLink.shp")
    sub.add_argument("--selection", type=json.loads, required=True,
                     help='JSON: road class -> list of formOfWay values or null')

    sub = step("settlement", "settlement mask for one minimum size")
    sub.add_argument("--built", type=Path, required=True)
    sub.add_argument("--road-lines", type=Path, help="barrier road lines, taken out after the size filter")
    sub.add_argument("--min-settlement-ha", type=float, required=True)
    sub.add_argument("--layer", required=True)
    sub.add_argument("--directions", type=int, default=8, choices=[4, 8])
    sub.add_argument("--water", type=Path, help="water mask: join settlements across narrow water")
    sub.add_argument("--water-bridge-m", type=float, default=0, help="widest water gap bridged (0 = none)")

    sub = step("settlement-area", "area of the settlement patch each built cell belongs to")
    sub.add_argument("--built", type=Path, required=True)
    sub.add_argument("--road-lines", type=Path, help="barrier road lines, set to NaN after patches are formed")
    sub.add_argument("--layer", required=True)
    sub.add_argument("--directions", type=int, default=8, choices=[4, 8])
    sub.add_argument("--water", type=Path, help="water mask: join settlements across narrow water")
    sub.add_argument("--water-bridge-m", type=float, default=0, help="widest water gap bridged (0 = none)")

    sub = step("isolation", "distance from each small settlement to the nearest town, on its cells")
    sub.add_argument("--built", type=Path, required=True)
    sub.add_argument("--road-lines", type=Path, help="barrier road lines, set to NaN after patches are formed")
    sub.add_argument("--min-ha", type=float, required=True, help="smallest settlement")
    sub.add_argument("--small-ha", type=float, required=True, help="settlements below this are measured")
    sub.add_argument("--town-ha", type=float, required=True, help="smallest town")
    sub.add_argument("--layer", required=True)
    sub.add_argument("--directions", type=int, default=8, choices=[4, 8])
    sub.add_argument("--water", type=Path, help="water mask: join settlements across narrow water")
    sub.add_argument("--water-bridge-m", type=float, default=0, help="widest water gap bridged (0 = none)")

    sub = step("edge-ratio", "edge ratio of settlement and one vegetation composite at one window radius")
    sub.add_argument("--settlement", type=Path, required=True)
    sub.add_argument("--vegetation", type=Path, required=True)
    sub.add_argument("--radius-m", type=float, required=True)
    sub.add_argument("--layer", required=True)

    sub = step("patches", "patch ids and area for one vegetation composite (--output is the ids file)")
    sub.add_argument("--mask", type=Path, required=True)
    sub.add_argument("--area-output", type=Path, required=True)
    sub.add_argument("--layer", required=True)
    sub.add_argument("--corner-barrier", type=Path,
                     help="barrier mask: apply the corner rule (config block_barrier_corners)")
    sub.add_argument("--nodata-barrier", action=argparse.BooleanOptionalAction, default=True,
                     help="with --corner-barrier, count NoData as barrier too")

    sub = step("enclosure", "enclosure of vegetation patches by settlement")
    sub.add_argument("--ids", type=Path, required=True)
    sub.add_argument("--settlement", type=Path, required=True)
    sub.add_argument("--barrier", type=Path, required=True)
    sub.add_argument("--layer", required=True)
    sub.add_argument("--built", type=Path, help="all built land: sides on built land that is not settlement are counted apart (minor_built)")
    sub.add_argument("--road", type=Path, action="append", default=[],
                     help="major-road layer (repeatable): sides facing a road count as what lies across it")
    sub.add_argument("--road-across-m", type=float, default=100,
                     help="with --road: how far across a road to look, in metres")
    sub.add_argument("--sides-output", type=Path, help="island table: area and perimeter sides of each patch (CSV)")
    sub.add_argument("--pairs-output", type=Path,
                     help="road pair table: sides looking across a road onto another patch (CSV)")
    sub.add_argument("--composite", help="composite column of the island table")
    sub.add_argument("--min-settlement-ha", type=float, help="min_settlement_ha column of the island table")

    sub = step("patch-areas", "area of each vegetation patch within each zone (CSV)", tagged=False)
    sub.add_argument("--ids", type=Path, required=True, help="patch id layer of one composite")
    sub.add_argument("--zones", type=Path, required=True)
    sub.add_argument("--id-field", required=True)
    sub.add_argument("--composite", required=True)

    def zone_options(sub):
        sub.add_argument("--zones", type=Path, required=True)
        sub.add_argument("--id-field", required=True)
        sub.add_argument("--min-settlement-ha", type=float, nargs="+", required=True,
                         help="classic minimum settlement sizes S")

    sub = step("zone-edge", "urban edge per zone and facing vegetation patch (CSV)", tagged=False)
    sub.add_argument("--sides", type=Path, required=True, help="edge_sides layer")
    sub.add_argument("--ids", type=Path, required=True, help="edge_patch_id layer")
    sub.add_argument("--settlement-area", type=Path, required=True, help="settlement_patch_area layer")
    sub.add_argument("--composite", required=True)
    zone_options(sub)

    sub = step("zone-settlement-area", "settlement area per zone for each S (CSV)", tagged=False)
    sub.add_argument("--settlement-area", type=Path, required=True, help="settlement_patch_area layer")
    zone_options(sub)

    sub = step("zone-classic", "settlement area per zone by classic level (CSV)", tagged=False)
    sub.add_argument("--settlement-area", type=Path, required=True, help="settlement_patch_area layer")
    sub.add_argument("--distances", type=_layer, nargs="+", required=True, metavar="L=PATH",
                     help="surface distance layer per minimum vegetation patch size L in ha (0 = any patch)")
    sub.add_argument("--reach-m", type=float, nargs="+", required=True, help="surface reach values d")
    sub.add_argument("--composite", required=True)
    zone_options(sub)

    sub = step("level-codes", "code each cell by its combination of RUI test levels, one composite "
                              "(--output is the code raster)")
    sub.add_argument("--inputs", type=_layer, nargs="+", required=True, metavar="KEY=PATH",
                     help="single-band layer per read key of ukrui.levels.level_codes (not island_<k>)")
    sub.add_argument("--island-layers", type=_layer, nargs="+", required=True, metavar="ENC,FLOOR,MAX=PATH",
                     help="surface_distance_island layer per island parameter set")
    sub.add_argument("--sides", type=Path, required=True, help="island table (vegetation_patch_sides.csv)")
    sub.add_argument("--road-pairs", type=Path, help="road pair table; omit for no groups across roads")
    sub.add_argument("--composite", required=True)
    sub.add_argument("--island-settlement-ha", type=float, required=True, help="enclosing settlement size")
    for name, help_text in [("reach-m", "surface reach values d"),
                            ("large-patch-ha", "classic minimum vegetation patch sizes L above 0"),
                            ("size-ha", "settlement size thresholds (config.size_levels_ha())"),
                            ("town-ha", "isolated town sizes"), ("town-distance-m", "isolated distances"),
                            ("share-min", "intermix vegetation shares"), ("ratio-min", "intermix edge ratios")]:
        sub.add_argument(f"--{name}", type=float, nargs="+", required=True, help=help_text)
    sub.add_argument("--nearby-ha", type=float, required=True, help="nearby-settlement condition: size")
    sub.add_argument("--nearby-distance-m", type=float, required=True, help="nearby-settlement condition: distance")
    sub.add_argument("--strip-rows", type=int, required=True, help="rows per strip, a multiple of 256")
    sub.add_argument("--lookup-output", type=Path, required=True, help="code lookup (Parquet)")
    sub.add_argument("--sets-output", type=Path, required=True, help="CSV of the island sets behind each column")

    sub = step("zone-level-table", "area per zone of each combination of RUI test levels, one composite and "
                                   "zone set, from the code raster (Parquet)", tagged=False)
    sub.add_argument("--codes", type=Path, required=True, help="code raster from level-codes")
    sub.add_argument("--lookup", type=Path, required=True, help="code lookup from level-codes")
    sub.add_argument("--composite", required=True)
    sub.add_argument("--zones", type=Path, required=True)
    sub.add_argument("--id-field", required=True)

    sub = step("concat-tables", "one CSV from several with the same columns", tagged=False)
    sub.add_argument("--tables", type=Path, nargs="+", required=True)

    sub = step("edge", "urban edge of settlement against one composite (--output is the sides file)")
    sub.add_argument("--settlement", type=Path, required=True)
    sub.add_argument("--area", type=Path, required=True, help="patch area of the vegetation composite")
    sub.add_argument("--ids", type=Path, required=True, help="patch ids of the vegetation composite")
    sub.add_argument("--largest-output", type=Path, required=True)
    sub.add_argument("--patch-id-output", type=Path, required=True)
    sub.add_argument("--layer", required=True)

    sub = step("labels", "class-group shares of each patch", tagged=False)
    sub.add_argument("--ids", type=Path, required=True)
    sub.add_argument("--lcm", type=Path, required=True)
    sub.add_argument("--groups", type=_group, nargs="+", required=True, metavar="NAME=CODE,CODE")

    sub = step("combine-labels", "one labels table for all composites", tagged=False)
    sub.add_argument("--labels", type=_layer, nargs="+", required=True, metavar="NAME=PATH")
    return parser


def main(argv: list[str] | None = None) -> Path:
    """Run the step named in argv; returns the output path."""
    args = _parser().parse_args(argv)
    tags = provenance_tags(args.run, args.commit) if hasattr(args, "run") else None

    if args.step == "study-area":
        return pipeline.study_area_step(args.boundaries, args.buffer_m, args.output)
    if args.step == "clip":
        return pipeline.clip_step(args.lcm, args.study_area, args.output, tags, style_reference=args.style_reference)
    if args.step == "zones":
        return pipeline.zones_step(args.zones, args.id_field, args.id_name, args.study_area, args.output)
    if args.step == "square-zones":
        return pipeline.square_zones_step(args.study_area, args.size_m, args.id_name, args.lcm, args.output)
    if args.step == "mask":
        return pipeline.mask_step(args.lcm, args.codes, args.layer, args.output, tags,
                                  road_lines_path=args.road_lines, road_lines_as=args.road_lines_as)
    if args.step == "stack":
        return pipeline.stack_step(dict(args.layers), args.output, args.style_reference, tags)
    if args.step == "composition":
        return pipeline.composition_step(args.lcm, args.zones, args.id_field, args.codes, dict(args.groups),
                                         dict(args.composites), args.output)
    if args.step == "surface-distance":
        return pipeline.surface_distance_step(args.target, args.barrier, args.max_distance_m, args.layer,
                                              args.output, tags, nodata_barrier=args.nodata_barrier,
                                              block_corners=args.block_barrier_corners)
    if args.step == "surface-nearest":
        return pipeline.surface_nearest_step(args.target, args.barrier, args.max_distance_m, args.layer,
                                             args.output, tags, nodata_barrier=args.nodata_barrier,
                                             block_corners=args.block_barrier_corners)
    if args.step == "large-patch-distance":
        return pipeline.large_patch_distance_step(args.vegetation, args.patch_area, args.barrier, args.min_ha,
                                                  args.max_distance_m, args.layer, args.output, tags,
                                                  nodata_barrier=args.nodata_barrier,
                                                  block_corners=args.block_barrier_corners)
    if args.step == "island-distance":
        return pipeline.island_distance_step(args.vegetation, args.patch_ids, args.sides, args.road_pairs,
                                             args.barrier, args.composite, args.settlement_ha, args.enclosure_min,
                                             args.floor_min, args.max_ha, args.max_distance_m, args.layer,
                                             args.output, tags, nodata_barrier=args.nodata_barrier,
                                             block_corners=args.block_barrier_corners)
    if args.step == "straight-distance":
        return pipeline.straight_distance_step(args.target, args.layer, args.output, tags)
    if args.step == "focal-share":
        return pipeline.focal_share_step(args.mask, args.radius_m, args.layer, args.output, tags)
    if args.step == "focal-valid-fraction":
        return pipeline.focal_valid_fraction_step(args.mask, args.radius_m, args.layer, args.output, tags)
    if args.step == "roads":
        return pipeline.roads_step(args.built, args.tiles_dir, args.tile_pattern, args.selection,
                                   args.footprint_half_width_m, args.closing_radius_m, args.ribbon_distance_m,
                                   args.ribbon_share, args.output, args.road_output, tags)[0]
    if args.step == "settlement":
        return pipeline.settlement_step(args.built, args.min_settlement_ha, args.layer, args.output, tags,
                                        road_lines_path=args.road_lines, directions=args.directions,
                                        **_water(args))
    if args.step == "settlement-area":
        return pipeline.settlement_area_step(args.built, args.layer, args.output, tags,
                                             road_lines_path=args.road_lines, directions=args.directions,
                                             **_water(args))
    if args.step == "isolation":
        return pipeline.isolation_step(args.built, args.min_ha, args.small_ha, args.town_ha, args.layer,
                                       args.output, tags, road_lines_path=args.road_lines,
                                       directions=args.directions, **_water(args))
    if args.step == "edge-ratio":
        return pipeline.edge_ratio_step(args.settlement, args.vegetation, args.radius_m, args.layer, args.output,
                                        tags)
    if args.step == "road-lines":
        return pipeline.road_lines_step(args.reference, args.tiles_dir, args.tile_pattern, args.selection,
                                        args.output, tags)
    if args.step == "patches":
        return pipeline.vegetation_patches_step(args.mask, args.layer, args.output, args.area_output, tags,
                                                barrier_path=args.corner_barrier,
                                                nodata_barrier=args.nodata_barrier)[0]
    if args.step == "enclosure":
        columns = {name: value for name, value in (("composite", args.composite),
                                                   ("min_settlement_ha", args.min_settlement_ha)) if value is not None}
        return pipeline.enclosure_step(args.ids, args.settlement, args.barrier, args.layer, args.output, tags,
                                       sides_output=args.sides_output, table_columns=columns,
                                       built_path=args.built, road_paths=args.road,
                                       road_across_m=args.road_across_m, pairs_output=args.pairs_output)
    if args.step == "patch-areas":
        return pipeline.patch_areas_step(args.ids, args.zones, args.id_field, args.composite, args.output)
    if args.step == "zone-edge":
        return pipeline.zone_edge_step(args.sides, args.ids, args.settlement_area, args.zones, args.id_field,
                                       args.composite, args.min_settlement_ha, args.output)
    if args.step == "zone-settlement-area":
        return pipeline.zone_settlement_area_step(args.settlement_area, args.zones, args.id_field,
                                                  args.min_settlement_ha, args.output)
    if args.step == "zone-classic":
        # Order by L, as classic_levels needs increasing sizes.
        distances = sorted((float(size), path) for size, path in args.distances)
        return pipeline.zone_classic_step(args.settlement_area, [path for _, path in distances],
                                          [size for size, _ in distances], args.zones, args.id_field,
                                          args.composite, args.reach_m, args.min_settlement_ha, args.output)
    if args.step == "level-codes":
        spec = LevelSpec(reach_m=sorted(args.reach_m), large_patch_ha=sorted(args.large_patch_ha),
                         size_ha=sorted(args.size_ha), town_ha=sorted(args.town_ha),
                         town_distance_m=sorted(args.town_distance_m), nearby_ha=args.nearby_ha,
                         nearby_distance_m=args.nearby_distance_m, share_min=sorted(args.share_min),
                         ratio_min=sorted(args.ratio_min), n_island_sets=0)
        island_layers = {tuple(float(v) for v in key.split(",")): path for key, path in args.island_layers}
        return pipeline.level_codes_step(dict(args.inputs), island_layers, args.sides, args.road_pairs,
                                         args.composite, args.island_settlement_ha, spec, args.strip_rows,
                                         args.output, args.lookup_output, args.sets_output, tags)
    if args.step == "zone-level-table":
        return pipeline.zone_level_table_step(args.codes, args.lookup, args.composite, args.zones, args.id_field,
                                              args.output)
    if args.step == "concat-tables":
        return pipeline.concat_tables_step(args.tables, args.output)
    if args.step == "edge":
        return pipeline.edge_step(args.settlement, args.area, args.ids, args.layer, args.output,
                                  args.largest_output, args.patch_id_output, tags)[0]
    if args.step == "labels":
        return pipeline.labels_step(args.ids, args.lcm, dict(args.groups), args.output)
    if args.step == "combine-labels":
        return pipeline.combine_labels_step(dict(args.labels), args.output)
    raise AssertionError(f"unhandled step {args.step}")  # argparse rejects unknown steps first


if __name__ == "__main__":
    main(sys.argv[1:])
