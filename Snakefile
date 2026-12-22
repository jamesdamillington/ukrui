# Python raster pipeline (decided 2026-12-14; replaces the raster part of
# _targets.R once its outputs match R's). Run from the project root in the
# ukrui conda environment:
#
#   snakemake -n                                  # dry run: what would run
#   snakemake --cores 4                           # the config's default run
#   snakemake --cores 4 --config run=england_rui_2022
#
# Memory: each rule declares an estimate (resources: mem_mb, from
# ukrui.resources), so a memory limit lets Snakemake run as many jobs at once
# as fit, e.g. on the local workstation (64 GB) for England:
#   snakemake --cores 8 --resources mem_mb=56000 --config run=england_rui_2022
# and on the laptop (15 GB in WSL): --resources mem_mb=12000. Without
# --resources, only --cores limits how many jobs run.
#
# One rule per layer, so independent layers run in parallel (--cores). Each
# layer is a single-band GeoTIFF under neighbourhood/layers/<file>/; a VRT
# with R's file name stacks them with R's band names and style.
#
# Each rule runs its step in its own Python process (python -m ukrui.cli,
# decided 2026-12-14), so memory is freed after each job.
#
# Reruns: Snakemake reruns a rule when its input files, params or rule code
# change. Class codes and other settings are passed as params so a config
# edit reruns only the layers it affects. Edits inside the ukrui package are
# not detected: rerun the affected rules with --forcerun <rule>.
#
# Outputs carry config python.output_suffix (empty since the port was
# accepted; "_py" kept a trial run's outputs apart from R's). QGIS styles
# come from python.style_dir (qgis/<file name>.qml).

import math
import sys
from pathlib import Path

# ukrui first: importing it sets PROJ_DATA if unset, which GDAL (pyogrio) reads
# when first loaded (see ukrui/__init__.py).
import ukrui  # noqa: F401
import pyogrio

from ukrui.io import read_grid
from ukrui.config import LCM_CLASS_CODES, expand_composite_groups, load_run_config, run_class_sets, size_levels_ha
from ukrui.outputs import git_commit, output_file
from ukrui.focal import focal_radius_name
from ukrui.settlements import settlement_layer_name
from ukrui.classic import large_patch_layer_name
from ukrui.islands import island_set_name
import json

from ukrui.resources import (
    clip_cells, clip_shape, composition_mem_mb, edge_mem_mb, focal_mem_mb, layer_mem_mb, level_codes_mem_mb,
    roads_mem_mb, study_area_mem_mb, zone_classic_mem_mb, zone_edge_mem_mb, zone_level_table_mem_mb,
)

CFG = load_run_config("config/config.yml", config.get("run"))
RUN = CFG["run_name"]
SUFFIX = CFG["python"].get("output_suffix", "")
SETS = run_class_sets(CFG)
RUN_DIR = Path(CFG["derived_dir"]) / RUN
NB_DIR = RUN_DIR / "neighbourhood"
OUT_DIR = Path(CFG["output_dir"]) / RUN
# Zone sets (2026-12-22): the run's sets by name (config zone_sets), and the
# primary set, used by the tables built for one set only.
ZONE_SETS = CFG["zone_sets"]
PRIMARY_ZONE_SET = CFG["primary_zone_set"]
PRIMARY_ID = ZONE_SETS[PRIMARY_ZONE_SET]["id_name"]


def sets_pattern(source):
    """Regex matching the run's zone sets of one source (one that never
    matches if there are none), to send each set to its own zones rule."""
    names = [name for name, settings in ZONE_SETS.items() if settings["source"] == source]
    return "|".join(names) if names else "(?!)"


wildcard_constraints:
    zone_set="|".join(ZONE_SETS),
COMMIT = git_commit(".")
STYLE_DIR = Path(CFG["python"].get("style_dir", "qgis"))
# The Python running Snakemake (the ukrui environment), so steps run in it
# whether or not the environment is activated.
STEP = f"{sys.executable} -m ukrui.cli"
# Options every raster-writing step takes, for its provenance tags.
TAG_ARGS = f"--run {RUN} --commit {COMMIT}"

# Memory estimates (MB), from the clip's cell count, known before the clip
# exists: the study area's bounding box plus the buffer, on the source grid.
CLIP_ROWS, CLIP_COLUMNS = clip_shape(
    pyogrio.read_info(CFG["study_area_path"])["total_bounds"],
    CFG["study_area_buffer_m"],
    read_grid(CFG["lcm_path"]).cell_size,
)
CELLS = CLIP_ROWS * CLIP_COLUMNS
LAYER_MB = layer_mem_mb(CELLS)
FOCAL_MB = focal_mem_mb(CELLS)
EDGE_MB = edge_mem_mb(CELLS)
ZONE_EDGE_MB = zone_edge_mem_mb(CELLS)
ZONE_CLASSIC_MB = zone_classic_mem_mb(CELLS)
ROADS_MB = roads_mem_mb(CELLS)
# Level codes strips: rows per strip, and the halo of the largest reach d.
LEVEL_STRIP_ROWS = CFG["python"]["level_table_strip_rows"]
LEVEL_CODES_MB = level_codes_mem_mb(CLIP_ROWS, CLIP_COLUMNS, LEVEL_STRIP_ROWS,
                                    math.ceil(max(CFG["neighbourhood"]["reach_distance_m"])
                                              / read_grid(CFG["lcm_path"]).cell_size))
STUDY_AREA_MB = study_area_mem_mb(Path(CFG["study_area_path"]).stat().st_size)
COMPOSITION_MB = composition_mem_mb(CELLS)
# Zone selection reads the whole zones file (England LSOAs: 1.7 GB peak).
ZONES_MB = 2500
# Stacking writes a small VRT; combining reads small CSVs.
SMALL_MB = 500

CLASS_CODES = LCM_CLASS_CODES[CFG["lcm_scheme"]]
# run_class_sets() has already checked the class groups against the scheme.
COMPOSITE_CODES = expand_composite_groups(CFG["composite_groups"], CFG["class_groups"])
NB = CFG["neighbourhood"]
COMPOSITES = list(SETS["vegetation"])
EMBER_SETS = list(SETS["ember"])
MIN_SETTLEMENT_HA = NB["min_settlement_ha"]
ISLAND_SETTLEMENT_HA = NB["island_min_settlement_ha"]
# Minimum vegetation patch sizes for classic interface, and the cap on their
# distance layers: the largest reach d, as they are only compared with d.
LARGE_PATCH_HA = NB["large_patch_ha"]
LARGE_PATCH_CAP_M = max(NB["reach_distance_m"])
# Every island parameter set swept (enclosure, floor, maximum size).
ISLAND_SETS = [(e, f, m) for e in NB["island"]["enclosure_min"] for f in NB["island"]["floor_min"]
               for m in NB["max_island_ha"]]
if not set(ISLAND_SETTLEMENT_HA) <= set(MIN_SETTLEMENT_HA):
    raise ValueError("island_min_settlement_ha must be a subset of min_settlement_ha.")
# Classic minimum settlement sizes S. The zone edge table restricts the edge
# layers of the smallest settlement size to settlement patches >= S, so that
# size must not exceed any S.
CLASSIC_SETTLEMENT_HA = NB["classic_min_settlement_ha"]
EDGE_TABLE_SETTLEMENT = settlement_layer_name(min(MIN_SETTLEMENT_HA))
if min(MIN_SETTLEMENT_HA) > min(CLASSIC_SETTLEMENT_HA):
    raise ValueError("classic_min_settlement_ha must not be below the smallest min_settlement_ha.")
# Isolated interface (2026-12-21): distance from each small settlement to the
# nearest town, one layer per town size swept or used by the nearby
# condition. Intermix: edge ratio at the intermix window radius, from the
# same settlement mask as the zone edge table.
ISOLATED = NB["isolated"]
TOWN_HA = sorted(set(ISOLATED["town_min_ha"]) | {ISOLATED["nearby_settlement"]["min_ha"]})
# Settlement size thresholds of the level table's size column (2026-12-22):
# classic minimum sizes S, the isolated maximum size and the setting size
# cuts, so one column serves all three.
SIZE_LEVELS_HA = size_levels_ha(NB)
INTERMIX_RADIUS_M = NB["intermix"]["default"]["radius_m"]

# Major roads (config neighbourhood: roads, decided 2026-12-15), two
# independent parts. relabel_built: settlements form from the built land left
# after built road cells between settlements are relabelled road (rule
# roads); otherwise from LCM built land. barrier: one-cell road lines (rule
# road_lines) join the barrier mask, leave the vegetation masks, and leave
# settlement after its size filter.
ROADS = NB["roads"]
ROAD_TILES = (sorted(Path(ROADS["tiles_dir"]).glob(ROADS["tile_pattern"]))
              if ROADS["relabel_built"] or ROADS["barrier"] else [])
if (ROADS["relabel_built"] or ROADS["barrier"]) and not ROAD_TILES:
    raise FileNotFoundError(f"No {ROADS['tile_pattern']} files in {ROADS['tiles_dir']} (config roads.tiles_dir).")
ROAD_BANDS = (["built", "road"] if ROADS["relabel_built"] else []) + (["barrier_line"] if ROADS["barrier"] else [])

# Water bridging (config water_bridge_m, decided 2026-12-21): settlements
# are joined across water gaps up to WATER_BRIDGE_M wide, using a water mask
# of the water_bridge_groups. Off (no mask) when 0 or no groups.
WATER_BRIDGE_M = NB.get("water_bridge_m", 0)
WATER_BRIDGE = WATER_BRIDGE_M > 0 and bool(SETS["water"])

# Layers of each mask file, in R's band order: name -> class codes.
MASK_SETS = {
    "masks_base": {"built": SETS["built"], "barrier": SETS["barrier"]},
    # Water that settlements are joined across (not used by R).
    "masks_water": {"water": SETS["water"]} if WATER_BRIDGE else {},
    "masks_vegetation": SETS["vegetation"],
    "masks_ember": SETS["ember"],
    # Masks used only for focal share (config focal_extra_masks, e.g. urban).
    "masks_focal_extra": SETS["focal_extra"],
}
# A file with no bands (no focal_extra_masks) is not built.
MASK_SETS = {name: layers for name, layers in MASK_SETS.items() if layers}

# Focal share: one layer per mask and radius. Vegetation composites reuse
# their vegetation masks; the extra masks have their own mask file.
FOCAL_RADII = NB["focal_radius_m"]
FOCAL_MASKS = {
    **{name: ("masks_vegetation", name) for name in COMPOSITES},
    **{name: ("masks_focal_extra", name) for name in SETS["focal_extra"]},
}

# Every stacked file: R's file name -> its bands, in R's band order. Each
# band is a single-layer file written by one rule (LAYER below).
STACKS = {
    **{name: list(layers) for name, layers in MASK_SETS.items()},
    # Built land split into settlement built land and major road
    # (relabel_built) and barrier road lines (barrier).
    **({"roads": ROAD_BANDS} if ROAD_BANDS else {}),
    "surface_distance_vegetation": COMPOSITES,
    # Surface distance to vegetation in patches of at least L ha (classic
    # interface): one layer per composite and L, capped at the largest d.
    "surface_distance_large_patch": [f"{c}__{large_patch_layer_name(ha)}" for c in COMPOSITES for ha in LARGE_PATCH_HA],
    # Surface distance to the interface island patches of each island
    # parameter set (2026-12-21), for the level table's island reach test;
    # capped at the largest d.
    "surface_distance_island": [
        f"{c}__{settlement_layer_name(ha)}__{island_set_name(*s)}"
        for c in COMPOSITES for ha in ISLAND_SETTLEMENT_HA for s in ISLAND_SETS
    ],
    "straight_distance_ember": EMBER_SETS,
    # Surface distance from settlement, read at vegetation cells (vegetation
    # within d of settlement). One layer per settlement size, not per
    # composite: the distance spreads from settlement whatever the vegetation.
    "surface_distance_settlement": [settlement_layer_name(ha) for ha in MIN_SETTLEMENT_HA],
    "settlement_masks": [settlement_layer_name(ha) for ha in MIN_SETTLEMENT_HA],
    # Flat index of the nearest settlement cell by surface distance, within
    # the largest d (2026-12-21): a vegetation cell takes that cell's RUI type.
    "nearest_settlement": [EDGE_TABLE_SETTLEMENT],
    # Area of each built cell's settlement patch (2026-12-21), for per-cell
    # size rules such as the classic minimum settlement size.
    "settlement_patch_area": ["area_ha"],
    "patch_ids_vegetation": COMPOSITES,
    "patch_area_vegetation": COMPOSITES,
    "enclosure_vegetation": [
        f"{composite}__{settlement_layer_name(ha)}" for composite in COMPOSITES for ha in ISLAND_SETTLEMENT_HA
    ],
    # Urban edge: one layer per composite and settlement size (decided 2026-12-14).
    "edge_sides": [f"{c}__{settlement_layer_name(ha)}" for c in COMPOSITES for ha in MIN_SETTLEMENT_HA],
    "edge_largest_patch": [f"{c}__{settlement_layer_name(ha)}" for c in COMPOSITES for ha in MIN_SETTLEMENT_HA],
    # Id of that largest touching patch (2026-12-21), to sum edge per patch.
    "edge_patch_id": [f"{c}__{settlement_layer_name(ha)}" for c in COMPOSITES for ha in MIN_SETTLEMENT_HA],
    "focal_share": [f"{mask}__{focal_radius_name(r)}" for mask in FOCAL_MASKS for r in FOCAL_RADII],
    "focal_valid_fraction": [focal_radius_name(r) for r in FOCAL_RADII],
    # Isolated and intermix tests as layers (2026-12-21), so that any
    # threshold can be applied without recomputing.
    "settlement_isolation": [f"town_{ha:g}ha" for ha in TOWN_HA],
    "edge_ratio": [f"{c}__{focal_radius_name(INTERMIX_RADIUS_M)}" for c in COMPOSITES],
}


def out(folder, name, extension=".tif"):
    """Output path with the run's suffix, e.g. lcm_tiled_py.tif."""
    return str(output_file(folder, name, SUFFIX, extension))


LCM = out(RUN_DIR, "lcm_tiled")
STUDY_AREA = out(RUN_DIR, "study_area", ".gpkg")
# Zones of each zone set (layer zones; square sets also layer squares), and
# those of the primary set.
ZONE_SET_FILE = out(RUN_DIR / "zones", "{zone_set}", ".gpkg")
ZONES = ZONE_SET_FILE.replace("{zone_set}", PRIMARY_ZONE_SET)
# Zone tables: outputs/<run>/zones/<zone set>/ (2026-12-22).
ZONE_SET_OUT = OUT_DIR / "zones" / "{zone_set}"
PRIMARY_OUT = OUT_DIR / "zones" / PRIMARY_ZONE_SET
STACK = out(NB_DIR, "{file}", ".vrt")
LABELS = out(NB_DIR, "vegetation_patch_labels", ".csv")
# Island table: one row per composite, island settlement size and patch.
PATCH_SIDES = out(NB_DIR, "vegetation_patch_sides", ".csv")
# Sides looking across a major road onto another vegetation patch, by patch
# pair: the island rule's second pass (ukrui.islands, decided 2026-12-18).
ROAD_PAIRS = out(NB_DIR, "vegetation_patch_road_pairs", ".csv")
COMPOSITION = out(ZONE_SET_OUT, "zone_composition", ".csv")
# Area of each vegetation patch within each zone, all composites (R joins it
# to PATCH_SIDES to sum island area per zone for each candidate definition).
PATCH_AREA = out(PRIMARY_OUT, "zone_patch_area", ".csv")
# Zone tables for the classic and island edge rules (2026-12-21), all
# composites: edge per facing vegetation patch, settlement area (the
# denominator), and settlement area by classic level.
ZONE_EDGE = out(PRIMARY_OUT, "zone_edge", ".csv")
ZONE_SETTLEMENT = out(PRIMARY_OUT, "zone_settlement_area", ".csv")
ZONE_CLASSIC = out(PRIMARY_OUT, "zone_classic_levels", ".csv")
# Level table (option B, 2026-12-21), in two steps since 2026-12-22: per
# composite, a raster coding each cell by its combination of RUI test levels
# plus the code lookup (built once), then the area per zone of each
# combination for each zone set (Parquet), and the island parameter sets
# behind its island columns (CSV, beside the codes: not zone-specific). R
# applies type order to the table.
LEVEL_CODES = out(NB_DIR / "layers" / "level_codes", "{composite}")
LEVEL_LOOKUP = out(NB_DIR / "layers" / "level_codes", "{composite}__lookup", ".parquet")
LEVEL_TABLE = out(ZONE_SET_OUT / "level_table", "{composite}", ".parquet")
LEVEL_SETS = out(NB_DIR / "layers" / "level_codes", "{composite}__island_sets", ".csv")
# Time and peak memory of each job, to set memory resources from.
BENCHMARK = f"outputs/logs/benchmarks/{RUN}/{{rule}}/{{name}}.tsv"


def layer(file, band):
    """Single-layer file of one band of a stacked file."""
    return out(NB_DIR / "layers" / file, band)


def benchmark(rule, name):
    return BENCHMARK.format(rule=rule, name=name)


wildcard_constraints:
    file="|".join(STACKS),
    group="|".join(MASK_SETS),
    composite="|".join(COMPOSITES),
    ember_set="|".join(EMBER_SETS),
    min_ha=r"[0-9.]+",
    focal_mask="|".join(FOCAL_MASKS),
    radius=r"[0-9.]+",
    enclosure=r"[0-9.]+",
    floor=r"[0-9.]+",
    max_ha=r"[0-9.]+",


rule all:
    input:
        LCM,
        expand(ZONE_SET_FILE, zone_set=ZONE_SETS),
        expand(STACK, file=STACKS),
        LABELS,
        PATCH_SIDES,
        ROAD_PAIRS,
        expand(COMPOSITION, zone_set=ZONE_SETS),
        PATCH_AREA,
        ZONE_EDGE,
        ZONE_SETTLEMENT,
        ZONE_CLASSIC,
        expand(LEVEL_TABLE, composite=COMPOSITES, zone_set=ZONE_SETS),
        expand(LEVEL_SETS, composite=COMPOSITES),


def codes_arg(groups):
    """NAME=CODE,CODE ... for the groups options of ukrui.cli."""
    return " ".join(f"{name}={','.join(map(str, codes))}" for name, codes in groups.items())


rule study_area:
    input:
        CFG["study_area_path"],
    output:
        STUDY_AREA,
    params:
        buffer_m=CFG["study_area_buffer_m"],
    resources:
        mem_mb=STUDY_AREA_MB,
    benchmark:
        benchmark("study_area", "study_area")
    shell:
        "{STEP} study-area --boundaries {input:q} --buffer-m {params.buffer_m} --output {output:q}"


rule clip_lcm:
    input:
        lcm=CFG["lcm_path"],
        study_area=STUDY_AREA,
    output:
        LCM,
    params:
        style=STYLE_DIR / "lcm_tiled.tif",
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("clip_lcm", "lcm")
    shell:
        "{STEP} clip --lcm {input.lcm:q} --study-area {input.study_area:q} "
        "--style-reference {params.style:q} --output {output:q} {TAG_ARGS}"


# Zones of each zone set, one rule per source (config zone_sets).
rule select_zones:
    input:
        zones=lambda wc: ZONE_SETS[wc.zone_set]["path"],
        study_area=STUDY_AREA,
    output:
        ZONE_SET_FILE,
    wildcard_constraints:
        zone_set=sets_pattern("polygons"),
    params:
        id_field=lambda wc: ZONE_SETS[wc.zone_set]["id_field"],
        id_name=lambda wc: ZONE_SETS[wc.zone_set]["id_name"],
    resources:
        mem_mb=ZONES_MB,
    benchmark:
        benchmark("select_zones", "{zone_set}")
    shell:
        "{STEP} zones --zones {input.zones:q} --id-field {params.id_field} --id-name {params.id_name} "
        "--study-area {input.study_area:q} --output {output:q}"


rule square_zones:
    input:
        study_area=STUDY_AREA,
        lcm=LCM,
    output:
        ZONE_SET_FILE,
    wildcard_constraints:
        zone_set=sets_pattern("bng_squares"),
    params:
        size_m=lambda wc: ZONE_SETS[wc.zone_set]["size_m"],
        id_name=lambda wc: ZONE_SETS[wc.zone_set]["id_name"],
    resources:
        mem_mb=ZONES_MB,
    benchmark:
        benchmark("square_zones", "{zone_set}")
    shell:
        "{STEP} square-zones --study-area {input.study_area:q} --size-m {params.size_m} "
        "--id-name {params.id_name} --lcm {input.lcm:q} --output {output:q}"


rule zone_composition:
    input:
        lcm=LCM,
        zones=ZONE_SET_FILE,
    output:
        COMPOSITION,
    params:
        id_field=lambda wc: ZONE_SETS[wc.zone_set]["id_name"],
        codes=" ".join(map(str, CLASS_CODES)),
        groups=codes_arg(CFG["class_groups"]),
        composites=codes_arg(COMPOSITE_CODES),
    resources:
        mem_mb=COMPOSITION_MB,
    benchmark:
        benchmark("zone_composition", "{zone_set}")
    shell:
        "{STEP} composition --lcm {input.lcm:q} --zones {input.zones:q} --id-field {params.id_field} "
        "--codes {params.codes} --groups {params.groups} --composites {params.composites} --output {output:q}"


def road_lines_as(wc):
    """How barrier road lines enter a mask: set in the barrier mask, set out
    of the vegetation masks, or not at all (None)."""
    if not ROADS["barrier"]:
        return None
    if wc.group == "masks_base" and wc.band == "barrier":
        return "in"
    if wc.group == "masks_vegetation":
        return "out"
    return None


rule mask:
    input:
        lcm=LCM,
        road_lines=lambda wc: [layer("roads", "barrier_line")] if road_lines_as(wc) else [],
    output:
        layer("{group}", "{band}"),
    params:
        class_codes=lambda wc: MASK_SETS[wc.group][wc.band],
        road_lines=lambda wc, input: (f"--road-lines '{input.road_lines[0]}' --road-lines-as {road_lines_as(wc)}"
                                      if road_lines_as(wc) else ""),
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("mask", "{group}__{band}")
    shell:
        "{STEP} mask --lcm {input.lcm:q} --codes {params.class_codes} --layer {wildcards.band} "
        "{params.road_lines} --output {output:q} {TAG_ARGS}"


rule surface_distance:
    input:
        target=layer("masks_vegetation", "{composite}"),
        barrier=layer("masks_base", "barrier"),
    output:
        layer("surface_distance_vegetation", "{composite}"),
    params:
        max_distance_m=NB["max_surface_distance_m"],
        nodata_barrier="--nodata-barrier" if NB["nodata_barrier"] else "--no-nodata-barrier",
        block_corners="--block-barrier-corners" if NB["block_barrier_corners"] else "--no-block-barrier-corners",
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("surface_distance", "{composite}")
    shell:
        "{STEP} surface-distance --target {input.target:q} --barrier {input.barrier:q} "
        "--max-distance-m {params.max_distance_m} {params.nodata_barrier} {params.block_corners} "
        "--layer {wildcards.composite} --output {output:q} {TAG_ARGS}"


rule surface_distance_island:
    input:
        vegetation=layer("masks_vegetation", "{composite}"),
        ids=layer("patch_ids_vegetation", "{composite}"),
        sides=PATCH_SIDES,
        pairs=ROAD_PAIRS,
        barrier=layer("masks_base", "barrier"),
    output:
        layer("surface_distance_island",
              "{composite}__settlement_{min_ha}ha__enc{enclosure}_floor{floor}_max{max_ha}ha"),
    params:
        max_distance_m=LARGE_PATCH_CAP_M,
        nodata_barrier="--nodata-barrier" if NB["nodata_barrier"] else "--no-nodata-barrier",
        block_corners="--block-barrier-corners" if NB["block_barrier_corners"] else "--no-block-barrier-corners",
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("surface_distance_island",
                  "{composite}__settlement_{min_ha}ha__enc{enclosure}_floor{floor}_max{max_ha}ha")
    shell:
        "{STEP} island-distance --vegetation {input.vegetation:q} --patch-ids {input.ids:q} "
        "--sides {input.sides:q} --road-pairs {input.pairs:q} --barrier {input.barrier:q} "
        "--composite {wildcards.composite} --settlement-ha {wildcards.min_ha} "
        "--enclosure-min {wildcards.enclosure} --floor-min {wildcards.floor} --max-ha {wildcards.max_ha} "
        "--max-distance-m {params.max_distance_m} {params.nodata_barrier} {params.block_corners} "
        "--layer {wildcards.composite}__settlement_{wildcards.min_ha}ha__enc{wildcards.enclosure}"
        "_floor{wildcards.floor}_max{wildcards.max_ha}ha --output {output:q} {TAG_ARGS}"


rule surface_distance_large_patch:
    input:
        vegetation=layer("masks_vegetation", "{composite}"),
        area=layer("patch_area_vegetation", "{composite}"),
        barrier=layer("masks_base", "barrier"),
    output:
        layer("surface_distance_large_patch", "{composite}__patch_{min_ha}ha"),
    params:
        max_distance_m=LARGE_PATCH_CAP_M,
        nodata_barrier="--nodata-barrier" if NB["nodata_barrier"] else "--no-nodata-barrier",
        block_corners="--block-barrier-corners" if NB["block_barrier_corners"] else "--no-block-barrier-corners",
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("surface_distance_large_patch", "{composite}__{min_ha}ha")
    shell:
        "{STEP} large-patch-distance --vegetation {input.vegetation:q} --patch-area {input.area:q} "
        "--barrier {input.barrier:q} --min-ha {wildcards.min_ha} --max-distance-m {params.max_distance_m} "
        "{params.nodata_barrier} {params.block_corners} --layer {wildcards.composite}__patch_{wildcards.min_ha}ha "
        "--output {output:q} {TAG_ARGS}"


rule surface_distance_settlement:
    input:
        target=layer("settlement_masks", "settlement_{min_ha}ha"),
        barrier=layer("masks_base", "barrier"),
    output:
        layer("surface_distance_settlement", "settlement_{min_ha}ha"),
    params:
        max_distance_m=NB["max_surface_distance_m"],
        nodata_barrier="--nodata-barrier" if NB["nodata_barrier"] else "--no-nodata-barrier",
        block_corners="--block-barrier-corners" if NB["block_barrier_corners"] else "--no-block-barrier-corners",
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("surface_distance_settlement", "{min_ha}ha")
    shell:
        "{STEP} surface-distance --target {input.target:q} --barrier {input.barrier:q} "
        "--max-distance-m {params.max_distance_m} {params.nodata_barrier} {params.block_corners} --layer settlement_{wildcards.min_ha}ha --output {output:q} "
        "{TAG_ARGS}"


rule nearest_settlement:
    input:
        target=layer("settlement_masks", "settlement_{min_ha}ha"),
        barrier=layer("masks_base", "barrier"),
    output:
        layer("nearest_settlement", "settlement_{min_ha}ha"),
    params:
        max_distance_m=max(NB["reach_distance_m"]),
        nodata_barrier="--nodata-barrier" if NB["nodata_barrier"] else "--no-nodata-barrier",
        block_corners="--block-barrier-corners" if NB["block_barrier_corners"] else "--no-block-barrier-corners",
    resources:
        # A surface distance job plus an int32 source index per cell.
        mem_mb=EDGE_MB,
    benchmark:
        benchmark("nearest_settlement", "{min_ha}ha")
    shell:
        "{STEP} surface-nearest --target {input.target:q} --barrier {input.barrier:q} "
        "--max-distance-m {params.max_distance_m} {params.nodata_barrier} {params.block_corners} "
        "--layer settlement_{wildcards.min_ha}ha --output {output:q} {TAG_ARGS}"


rule straight_distance:
    input:
        layer("masks_ember", "{ember_set}"),
    output:
        layer("straight_distance_ember", "{ember_set}"),
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("straight_distance", "{ember_set}")
    shell:
        "{STEP} straight-distance --target {input:q} --layer {wildcards.ember_set} --output {output:q} {TAG_ARGS}"


rule roads:
    input:
        built=layer("masks_base", "built"),
        tiles=ROAD_TILES,
    output:
        built=layer("roads", "built"),
        road=layer("roads", "road"),
    params:
        tiles_dir=ROADS["tiles_dir"],
        tile_pattern=ROADS["tile_pattern"],
        selection=json.dumps(ROADS["relabel_selection"], sort_keys=True),
        half_width_m=ROADS["footprint_half_width_m"],
        closing_radius_m=ROADS["closing_radius_m"],
        ribbon_distance_m=ROADS["ribbon_distance_m"],
        ribbon_share=ROADS["ribbon_share"],
    resources:
        mem_mb=ROADS_MB,
    benchmark:
        benchmark("roads", "roads")
    shell:
        "{STEP} roads --built {input.built:q} --tiles-dir {params.tiles_dir:q} --tile-pattern {params.tile_pattern:q} "
        "--selection {params.selection:q} --footprint-half-width-m {params.half_width_m} "
        "--closing-radius-m {params.closing_radius_m} --ribbon-distance-m {params.ribbon_distance_m} "
        "--ribbon-share {params.ribbon_share} --output {output.built:q} --road-output {output.road:q} {TAG_ARGS}"


rule road_lines:
    input:
        # Any mask on the run's grid, for NoData; not the barrier mask, which
        # depends on this rule.
        reference=layer("masks_base", "built"),
        tiles=ROAD_TILES,
    output:
        layer("roads", "barrier_line"),
    params:
        tiles_dir=ROADS["tiles_dir"],
        tile_pattern=ROADS["tile_pattern"],
        selection=json.dumps(ROADS["barrier_selection"], sort_keys=True),
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("road_lines", "barrier_line")
    shell:
        "{STEP} road-lines --reference {input.reference:q} --tiles-dir {params.tiles_dir:q} "
        "--tile-pattern {params.tile_pattern:q} --selection {params.selection:q} --output {output:q} {TAG_ARGS}"


def water_args(wc, input):
    """Water bridging options for the settlement rules: the water mask and
    gap, or nothing (no bridging). The gap is in the command, so changing
    water_bridge_m reruns every rule that sizes settlements."""
    if not input.water:
        return ""
    return f"--water '{input.water[0]}' --water-bridge-m {WATER_BRIDGE_M:g}"


WATER_INPUT = [layer("masks_water", "water")] if WATER_BRIDGE else []


rule settlement:
    input:
        built=layer("roads", "built") if ROADS["relabel_built"] else layer("masks_base", "built"),
        road_lines=[layer("roads", "barrier_line")] if ROADS["barrier"] else [],
        water=WATER_INPUT,
    output:
        layer("settlement_masks", "settlement_{min_ha}ha"),
    params:
        road_lines=lambda wc, input: f"--road-lines '{input.road_lines[0]}'" if input.road_lines else "",
        water=water_args,
        directions=NB["patch_directions"],
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("settlement", "{min_ha}ha")
    shell:
        "{STEP} settlement --built {input.built:q} --min-settlement-ha {wildcards.min_ha} "
        "{params.road_lines} {params.water} --directions {params.directions} "
        "--layer settlement_{wildcards.min_ha}ha --output {output:q} {TAG_ARGS}"


rule settlement_area:
    input:
        built=layer("roads", "built") if ROADS["relabel_built"] else layer("masks_base", "built"),
        road_lines=[layer("roads", "barrier_line")] if ROADS["barrier"] else [],
        water=WATER_INPUT,
    output:
        layer("settlement_patch_area", "area_ha"),
    params:
        road_lines=lambda wc, input: f"--road-lines '{input.road_lines[0]}'" if input.road_lines else "",
        water=water_args,
        directions=NB["patch_directions"],
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("settlement_area", "area_ha")
    shell:
        "{STEP} settlement-area --built {input.built:q} {params.road_lines} {params.water} "
        "--directions {params.directions} "
        "--layer area_ha --output {output:q} {TAG_ARGS}"


rule isolation:
    input:
        built=layer("roads", "built") if ROADS["relabel_built"] else layer("masks_base", "built"),
        road_lines=[layer("roads", "barrier_line")] if ROADS["barrier"] else [],
        water=WATER_INPUT,
    output:
        layer("settlement_isolation", "town_{town_ha}ha"),
    params:
        road_lines=lambda wc, input: f"--road-lines '{input.road_lines[0]}'" if input.road_lines else "",
        water=water_args,
        min_ha=min(MIN_SETTLEMENT_HA),
        # Every settlement smaller than the town is measured (2026-12-22), so
        # remoteness is known for the setting axis, not only for isolated
        # candidates; the isolated size limit is applied from the size level.
        small_ha=lambda wc: wc.town_ha,
        directions=NB["patch_directions"],
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("isolation", "town_{town_ha}ha")
    shell:
        "{STEP} isolation --built {input.built:q} {params.road_lines} {params.water} --min-ha {params.min_ha} "
        "--small-ha {params.small_ha} --town-ha {wildcards.town_ha} --directions {params.directions} "
        "--layer town_{wildcards.town_ha}ha --output {output:q} {TAG_ARGS}"


rule edge_ratio:
    input:
        settlement=layer("settlement_masks", EDGE_TABLE_SETTLEMENT),
        vegetation=layer("masks_vegetation", "{composite}"),
    output:
        layer("edge_ratio", "{composite}__r{radius}m"),
    resources:
        mem_mb=FOCAL_MB,
    benchmark:
        benchmark("edge_ratio", "{composite}__r{radius}m")
    shell:
        "{STEP} edge-ratio --settlement {input.settlement:q} --vegetation {input.vegetation:q} "
        "--radius-m {wildcards.radius} --layer {wildcards.composite}__r{wildcards.radius}m "
        "--output {output:q} {TAG_ARGS}"


rule focal_share:
    input:
        lambda wc: layer(*FOCAL_MASKS[wc.focal_mask]),
    output:
        layer("focal_share", "{focal_mask}__r{radius}m"),
    resources:
        mem_mb=FOCAL_MB,
    benchmark:
        benchmark("focal_share", "{focal_mask}__r{radius}m")
    shell:
        "{STEP} focal-share --mask {input:q} --radius-m {wildcards.radius} "
        "--layer {wildcards.focal_mask}__r{wildcards.radius}m --output {output:q} {TAG_ARGS}"


rule focal_valid_fraction:
    input:
        # Any mask will do: all share the LCM raster's NoData.
        layer("masks_base", "built"),
    output:
        layer("focal_valid_fraction", "r{radius}m"),
    resources:
        mem_mb=FOCAL_MB,
    benchmark:
        benchmark("focal_valid_fraction", "r{radius}m")
    shell:
        "{STEP} focal-valid-fraction --mask {input:q} --radius-m {wildcards.radius} "
        "--layer r{wildcards.radius}m --output {output:q} {TAG_ARGS}"


rule vegetation_patches:
    input:
        mask=layer("masks_vegetation", "{composite}"),
        # The corner rule, as in the surface-distance path search.
        barrier=[layer("masks_base", "barrier")] if NB["block_barrier_corners"] else [],
    output:
        ids=layer("patch_ids_vegetation", "{composite}"),
        area=layer("patch_area_vegetation", "{composite}"),
    params:
        corner_barrier=lambda wc, input: (
            f"--corner-barrier '{input.barrier[0]}' "
            + ("--nodata-barrier" if NB["nodata_barrier"] else "--no-nodata-barrier")
            if input.barrier else ""),
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("vegetation_patches", "{composite}")
    shell:
        "{STEP} patches --mask {input.mask:q} {params.corner_barrier} --layer {wildcards.composite} "
        "--output {output.ids:q} --area-output {output.area:q} {TAG_ARGS}"


rule enclosure:
    input:
        ids=layer("patch_ids_vegetation", "{composite}"),
        settlement=layer("settlement_masks", "settlement_{min_ha}ha"),
        barrier=layer("masks_base", "barrier"),
        # All built land: sides on built land that is not settlement (small
        # built patches, relabelled major roads) are counted apart in the
        # island table (minor_built); enclosure still counts them as open
        # land (leaving them out was reverted on 2026-12-18).
        built=layer("masks_base", "built"),
        # Major roads (barrier lines, relabelled road cells): a side facing
        # a road counts as what lies straight across it (decided 2026-12-18).
        roads=[layer("roads", band) for band in ROAD_BANDS if band != "built"],
    output:
        enclosure=layer("enclosure_vegetation", "{composite}__settlement_{min_ha}ha"),
        # Island table: area and perimeter sides of each patch (R applies the
        # island rules to it).
        sides=out(NB_DIR / "layers" / "vegetation_patch_sides", "{composite}__settlement_{min_ha}ha", ".csv"),
        pairs=out(NB_DIR / "layers" / "vegetation_patch_road_pairs", "{composite}__settlement_{min_ha}ha", ".csv"),
    params:
        roads=lambda wc, input: (" ".join(f"--road '{path}'" for path in input.roads)
                                 + f" --road-across-m {NB['island_road_across_m']}") if input.roads else "",
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("enclosure", "{composite}__settlement_{min_ha}ha")
    shell:
        "{STEP} enclosure --ids {input.ids:q} --settlement {input.settlement:q} --barrier {input.barrier:q} "
        "--built {input.built:q} {params.roads} --layer {wildcards.composite}__settlement_{wildcards.min_ha}ha --output {output.enclosure:q} "
        "--sides-output {output.sides:q} --pairs-output {output.pairs:q} --composite {wildcards.composite} --min-settlement-ha {wildcards.min_ha} "
        "{TAG_ARGS}"


rule combine_patch_sides:
    input:
        expand(out(NB_DIR / "layers" / "vegetation_patch_sides", "{composite}__settlement_{min_ha}ha", ".csv"),
               composite=COMPOSITES, min_ha=ISLAND_SETTLEMENT_HA),
    output:
        PATCH_SIDES,
    resources:
        mem_mb=SMALL_MB,
    shell:
        "{STEP} concat-tables --tables {input:q} --output {output:q}"


rule combine_road_pairs:
    input:
        expand(out(NB_DIR / "layers" / "vegetation_patch_road_pairs", "{composite}__settlement_{min_ha}ha", ".csv"),
               composite=COMPOSITES, min_ha=ISLAND_SETTLEMENT_HA),
    output:
        ROAD_PAIRS,
    resources:
        mem_mb=SMALL_MB,
    shell:
        "{STEP} concat-tables --tables {input:q} --output {output:q}"


rule edge:
    input:
        settlement=layer("settlement_masks", "settlement_{min_ha}ha"),
        area=layer("patch_area_vegetation", "{composite}"),
        ids=layer("patch_ids_vegetation", "{composite}"),
    output:
        sides=layer("edge_sides", "{composite}__settlement_{min_ha}ha"),
        largest=layer("edge_largest_patch", "{composite}__settlement_{min_ha}ha"),
        patch_id=layer("edge_patch_id", "{composite}__settlement_{min_ha}ha"),
    resources:
        # Several float32 and int32 arrays at once (London SE 1.93 GB with the
        # patch id pass, 2026-12-21).
        mem_mb=EDGE_MB,
    benchmark:
        benchmark("edge", "{composite}__settlement_{min_ha}ha")
    shell:
        "{STEP} edge --settlement {input.settlement:q} --area {input.area:q} --ids {input.ids:q} "
        "--layer {wildcards.composite}__settlement_{wildcards.min_ha}ha --output {output.sides:q} "
        "--largest-output {output.largest:q} --patch-id-output {output.patch_id:q} {TAG_ARGS}"


rule labels:
    input:
        ids=layer("patch_ids_vegetation", "{composite}"),
        lcm=LCM,
    output:
        out(NB_DIR / "layers" / "vegetation_patch_labels", "{composite}", ".csv"),
    params:
        groups=codes_arg(SETS["labels"]),
    resources:
        mem_mb=LAYER_MB,
    benchmark:
        benchmark("labels", "{composite}")
    shell:
        "{STEP} labels --ids {input.ids:q} --lcm {input.lcm:q} --groups {params.groups} --output {output:q}"


rule combine_labels:
    input:
        expand(out(NB_DIR / "layers" / "vegetation_patch_labels", "{composite}", ".csv"), composite=COMPOSITES),
    output:
        LABELS,
    params:
        labels=lambda wc, input: " ".join(f"{name}={path}" for name, path in zip(COMPOSITES, input)),
    resources:
        mem_mb=SMALL_MB,
    shell:
        "{STEP} combine-labels --labels {params.labels} --output {output:q}"


rule patch_areas:
    input:
        ids=layer("patch_ids_vegetation", "{composite}"),
        zones=ZONES,
    output:
        # Intermediate, one per composite so they run in parallel.
        out(NB_DIR / "layers" / "zone_patch_area", "{composite}", ".csv"),
    params:
        id_field=PRIMARY_ID,
    resources:
        mem_mb=COMPOSITION_MB,
    benchmark:
        benchmark("patch_areas", "{composite}")
    shell:
        "{STEP} patch-areas --ids {input.ids:q} --zones {input.zones:q} --id-field {params.id_field} "
        "--composite {wildcards.composite} --output {output:q}"


rule combine_patch_areas:
    input:
        expand(out(NB_DIR / "layers" / "zone_patch_area", "{composite}", ".csv"), composite=COMPOSITES),
    output:
        PATCH_AREA,
    resources:
        mem_mb=SMALL_MB,
    shell:
        "{STEP} concat-tables --tables {input:q} --output {output:q}"


rule stack:
    input:
        lambda wc: [layer(wc.file, band) for band in STACKS[wc.file]],
    output:
        STACK,
    params:
        layers=lambda wc, input: " ".join(f"{band}={path}" for band, path in zip(STACKS[wc.file], input)),
        style=lambda wc: STYLE_DIR / f"{wc.file}.tif",
    resources:
        mem_mb=SMALL_MB,
    shell:
        "{STEP} stack --layers {params.layers} --style-reference {params.style:q} --output {output:q} {TAG_ARGS}"


def zone_args():
    """Options shared by the zone table commands."""
    return (f"--id-field {PRIMARY_ID} --min-settlement-ha "
            + " ".join(f"{ha:g}" for ha in CLASSIC_SETTLEMENT_HA))


rule zone_edge:
    input:
        sides=layer("edge_sides", f"{{composite}}__{EDGE_TABLE_SETTLEMENT}"),
        ids=layer("edge_patch_id", f"{{composite}}__{EDGE_TABLE_SETTLEMENT}"),
        area=layer("settlement_patch_area", "area_ha"),
        zones=ZONES,
    output:
        # Intermediate, one per composite so they run in parallel.
        out(NB_DIR / "layers" / "zone_edge", "{composite}", ".csv"),
    params:
        zone_args=zone_args(),
    resources:
        mem_mb=ZONE_EDGE_MB,
    benchmark:
        benchmark("zone_edge", "{composite}")
    shell:
        "{STEP} zone-edge --sides {input.sides:q} --ids {input.ids:q} --settlement-area {input.area:q} "
        "--zones {input.zones:q} --composite {wildcards.composite} {params.zone_args} --output {output:q}"


rule combine_zone_edge:
    input:
        expand(out(NB_DIR / "layers" / "zone_edge", "{composite}", ".csv"), composite=COMPOSITES),
    output:
        ZONE_EDGE,
    resources:
        mem_mb=SMALL_MB,
    shell:
        "{STEP} concat-tables --tables {input:q} --output {output:q}"


rule zone_settlement_area:
    input:
        area=layer("settlement_patch_area", "area_ha"),
        zones=ZONES,
    output:
        ZONE_SETTLEMENT,
    params:
        zone_args=zone_args(),
    resources:
        mem_mb=ZONE_EDGE_MB,
    benchmark:
        benchmark("zone_settlement_area", "area_ha")
    shell:
        "{STEP} zone-settlement-area --settlement-area {input.area:q} --zones {input.zones:q} "
        "{params.zone_args} --output {output:q}"


def classic_distances(wildcards):
    """L=PATH pairs: any patch (L = 0) and each large_patch_ha layer."""
    pairs = {"0": layer("surface_distance_vegetation", wildcards.composite)}
    for ha in LARGE_PATCH_HA:
        pairs[f"{ha:g}"] = layer("surface_distance_large_patch", f"{wildcards.composite}__{large_patch_layer_name(ha)}")
    return pairs


rule zone_classic:
    input:
        unpack(lambda wc: {"area": layer("settlement_patch_area", "area_ha"), "zones": ZONES,
                           "distances": list(classic_distances(wc).values())}),
    output:
        out(NB_DIR / "layers" / "zone_classic_levels", "{composite}", ".csv"),
    params:
        distances=lambda wc: " ".join(f"{size}='{path}'" for size, path in classic_distances(wc).items()),
        reach=" ".join(f"{d:g}" for d in NB["reach_distance_m"]),
        zone_args=zone_args(),
    resources:
        mem_mb=ZONE_CLASSIC_MB,
    benchmark:
        benchmark("zone_classic", "{composite}")
    shell:
        "{STEP} zone-classic --settlement-area {input.area:q} --distances {params.distances} "
        "--reach-m {params.reach} --zones {input.zones:q} --composite {wildcards.composite} "
        "{params.zone_args} --output {output:q}"


def level_inputs(wildcards):
    """Read key -> layer file for the level codes of one composite
    (ukrui.levels.level_codes)."""
    c = wildcards.composite
    radius = focal_radius_name(INTERMIX_RADIUS_M)
    settlement = settlement_layer_name(min(MIN_SETTLEMENT_HA))
    inputs = {
        "settlement": layer("settlement_masks", settlement),
        "vegetation": layer("masks_vegetation", c),
        "distance_L0": layer("surface_distance_vegetation", c),
        **{f"distance_L{L:g}": layer("surface_distance_large_patch", f"{c}__{large_patch_layer_name(L)}")
           for L in LARGE_PATCH_HA},
        "settlement_area": layer("settlement_patch_area", "area_ha"),
        **{f"town_{t:g}ha": layer("settlement_isolation", f"town_{t:g}ha") for t in TOWN_HA},
        "share": layer("focal_share", f"{c}__{radius}"),
        "ratio": layer("edge_ratio", f"{c}__{radius}"),
        "settlement_distance": layer("surface_distance_settlement", settlement),
        "nearest": layer("nearest_settlement", settlement),
        # Vegetation patch ids: island cells beyond reach of settlement take
        # their enclosing settlement's setting (2026-12-22).
        "patch_ids": layer("patch_ids_vegetation", c),
    }
    if settlement != EDGE_TABLE_SETTLEMENT:
        raise ValueError("The level codes assume nearest_settlement is built for the smallest settlement size.")
    return inputs


def level_island_layers(wildcards):
    """(enclosure, floor, max) -> surface_distance_island layer."""
    ha = ISLAND_SETTLEMENT_HA[0]
    return {s: layer("surface_distance_island",
                     f"{wildcards.composite}__{settlement_layer_name(ha)}__{island_set_name(*s)}")
            for s in ISLAND_SETS}


if len(ISLAND_SETTLEMENT_HA) != 1:
    raise ValueError("The level codes need one island_min_settlement_ha.")


rule level_codes:
    input:
        unpack(lambda wc: {"sides": PATCH_SIDES, "pairs": ROAD_PAIRS,
                           "layers": list(level_inputs(wc).values()),
                           "islands": list(level_island_layers(wc).values())}),
    output:
        codes=LEVEL_CODES,
        lookup=LEVEL_LOOKUP,
        sets=LEVEL_SETS,
    params:
        inputs=lambda wc: " ".join(f"{key}='{path}'" for key, path in level_inputs(wc).items()),
        islands=lambda wc: " ".join(f"{e:g},{f:g},{m:g}='{path}'"
                                    for (e, f, m), path in level_island_layers(wc).items()),
        thresholds=" ".join([
            "--reach-m", *[f"{d:g}" for d in NB["reach_distance_m"]],
            "--large-patch-ha", *[f"{L:g}" for L in LARGE_PATCH_HA],
            "--size-ha", *[f"{s:g}" for s in SIZE_LEVELS_HA],
            "--town-ha", *[f"{t:g}" for t in TOWN_HA],
            "--town-distance-m", *[f"{d:g}" for d in ISOLATED["distance_m"]],
            "--nearby-ha", f"{ISOLATED['nearby_settlement']['min_ha']:g}",
            "--nearby-distance-m", f"{ISOLATED['nearby_settlement']['distance_m']:g}",
            "--share-min", *[f"{v:g}" for v in NB["intermix"]["share_min"]],
            "--ratio-min", *[f"{v:g}" for v in NB["intermix"]["ratio_min"]],
        ]),
    resources:
        mem_mb=LEVEL_CODES_MB,
    benchmark:
        benchmark("level_codes", "{composite}")
    shell:
        "{STEP} level-codes --inputs {params.inputs} --island-layers {params.islands} --sides {input.sides:q} "
        "--road-pairs {input.pairs:q} --composite {wildcards.composite} "
        "--island-settlement-ha {ISLAND_SETTLEMENT_HA[0]} {params.thresholds} --strip-rows {LEVEL_STRIP_ROWS} "
        "--output {output.codes:q} --lookup-output {output.lookup:q} --sets-output {output.sets:q} {TAG_ARGS}"


# One exactextract pass of the code raster over one zone set (2026-12-22): a
# new zone set reruns only this rule, not level_codes.
rule level_table:
    input:
        codes=LEVEL_CODES,
        lookup=LEVEL_LOOKUP,
        zones=ZONE_SET_FILE,
    output:
        LEVEL_TABLE,
    params:
        id_field=lambda wc: ZONE_SETS[wc.zone_set]["id_name"],
    resources:
        mem_mb=zone_level_table_mem_mb(),
    benchmark:
        benchmark("level_table", "{zone_set}__{composite}")
    shell:
        "{STEP} zone-level-table --codes {input.codes:q} --lookup {input.lookup:q} "
        "--composite {wildcards.composite} --zones {input.zones:q} --id-field {params.id_field} "
        "--output {output:q}"


rule combine_zone_classic:
    input:
        expand(out(NB_DIR / "layers" / "zone_classic_levels", "{composite}", ".csv"), composite=COMPOSITES),
    output:
        ZONE_CLASSIC,
    resources:
        mem_mb=SMALL_MB,
    shell:
        "{STEP} concat-tables --tables {input:q} --output {output:q}"
