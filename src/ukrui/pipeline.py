"""Pipeline steps: one function per Snakemake rule (Snakefile at the root).

Each step reads its input files, calls the analytical functions and writes
one output, tagged with its provenance. Like ukrui.io, these functions touch
files; the analysis itself stays in the other modules, so a step is only
reading, one call and writing. Steps take plain values (paths, class codes,
metres), not the config, so Snakemake can see exactly which settings each
output depends on and rerun only what a config change affects.
"""

from dataclasses import replace
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from exactextract.raster import RasterioRasterSource

from ukrui import MASK_NODATA
from ukrui.classic import large_patch_mask
from ukrui.clip import LCM_BAND_NAMES, buffer_study_area, clip_raster, select_zones, study_area
from ukrui.distances import straight_distance, surface_distance, surface_nearest
from ukrui.edge_ratio import edge_ratio
from ukrui.edges import touching_patch_id, urban_edge
from ukrui.focal import focal_radius_name, focal_share, focal_valid_fraction, focal_window
from ukrui.islands import (
    enclosure_from_sides, island_patch_ids, perimeter_sides_by_id, road_groups, vegetation_enclosure,
)
from ukrui.levels import LevelSpec, level_codes, zone_level_table
from ukrui.isolated import isolation_layers
from ukrui.io import (
    BLOCK_SIZE, check_same_grid, copy_style, read_band_rows, read_bands, read_grid, read_zones, row_writer,
    write_bands, write_stack_vrt, write_vector_layers,
)
from ukrui.masks import LCM_NODATA, class_mask
from ukrui.zonal import (
    zonal_classic_levels,
    zonal_edge_by_patch,
    zonal_patch_areas,
    zonal_settlement_area,
    zone_composition,
)
from ukrui.roads import centreline_distance, read_road_links, relabel_built, road_footprint, road_lines
from ukrui.patches import patch_area, patch_area_by_id, patch_class_shares, patch_ids
from ukrui.settlements import settlement_patch_ids, threshold_settlement, water_bridge_radius_cells, water_bridges
from ukrui.zone_sets import bng_squares, check_squares_hold_whole_cells, whole_squares

# Layer names in the study-area GeoPackage.
STUDY_AREA_LAYER = "study_area"
BUFFERED_LAYER = "buffered"


def study_area_step(boundaries_path: str | Path, buffer_m: float, output: str | Path) -> Path:
    """Dissolve the study-area boundaries and buffer them, both kept as
    layers of one GeoPackage: the buffer bounds the clip, the unbuffered
    area selects the zones."""
    area = study_area(gpd.read_file(boundaries_path))
    return write_vector_layers(output, {STUDY_AREA_LAYER: area, BUFFERED_LAYER: buffer_study_area(area, buffer_m)})


def clip_step(
    lcm_path: str | Path, study_area_path: str | Path, output: str | Path, tags: dict,
    style_reference: str | Path | None = None,
) -> Path:
    """Clip the source LCM (bands class, probability, purity) to the
    buffered study area, styled from style_reference (its .qml) if given
    and present."""
    buffered = gpd.read_file(study_area_path, layer=BUFFERED_LAYER)
    bands, grid = clip_raster(lcm_path, buffered, band_names=LCM_BAND_NAMES)
    path = write_bands(output, bands, grid, "uint8", LCM_NODATA, tags=tags)
    if style_reference is not None:
        copy_style(style_reference, path)
    return path


def zones_step(
    zones_path: str | Path, id_field: str, id_name: str, study_area_path: str | Path, output: str | Path
) -> Path:
    """Select the zones whose point on surface lies in the unbuffered study
    area, with the id renamed (e.g. CODE -> LSOA21CD)."""
    area = gpd.read_file(study_area_path, layer=STUDY_AREA_LAYER)
    zones = select_zones(read_zones(zones_path, id_field, id_name), area)
    return write_vector_layers(output, {"zones": zones})


def square_zones_step(study_area_path: str | Path, size_m: int, id_name: str, lcm_path: str | Path,
                      output: str | Path) -> Path:
    """BNG squares of size_m as zones (zone sets, 2026-12-22): layer zones
    holds each square clipped to the unbuffered study area (the counting
    zone; area_ha is its area, square_area_ha the whole square's), layer
    squares the whole squares, for maps. Checks first that the squares hold
    whole cells of the run's LCM raster."""
    check_squares_hold_whole_cells(read_grid(lcm_path), size_m)
    area = gpd.read_file(study_area_path, layer=STUDY_AREA_LAYER)
    zones = bng_squares(area, size_m, id_name)
    return write_vector_layers(output, {"zones": zones, "squares": whole_squares(zones, size_m)})


def mask_step(lcm_path: str | Path, class_codes: list[int], layer: str, output: str | Path, tags: dict,
              road_lines_path: str | Path | None = None, road_lines_as: str | None = None) -> Path:
    """One class mask (1 in the class set, 0 other valid cells, 255
    NoData) as a single-band file whose band is named layer.

    With road_lines_path (road_lines_step()), valid cells on barrier road
    lines are set to 1 if road_lines_as is "in" (the barrier mask) or 0 if
    "out" (vegetation masks: road-line cells are barrier, not vegetation)."""
    bands, grid = read_bands(lcm_path, ["class"])
    mask = class_mask(bands["class"], class_codes)
    if road_lines_path is not None:
        if road_lines_as not in ("in", "out"):
            raise ValueError(f"road_lines_as must be 'in' or 'out', not {road_lines_as!r}")
        mask = _with_road_lines(mask, grid, road_lines_path, 1 if road_lines_as == "in" else 0)
    return write_bands(output, {layer: mask}, grid, "uint8", MASK_NODATA, tags=tags)


def _with_road_lines(mask: np.ndarray, grid, road_lines_path: str | Path, value: int) -> np.ndarray:
    """mask with its valid cells on road lines set to value (NoData kept)."""
    lines, lines_grid = _read_layer(road_lines_path)
    check_same_grid(grid, lines_grid)
    out = mask.copy()
    out[(lines == 1) & (mask != MASK_NODATA)] = value
    return out


def stack_step(layers: dict[str, str | Path], output: str | Path, style_reference: str | Path, tags: dict) -> Path:
    """Stack single-layer files into a VRT under R's file name, styled from
    style_reference (qgis/masks_vegetation.tif -> its .qml) if there is one."""
    path = write_stack_vrt(output, layers, tags=tags)
    copy_style(style_reference, path)
    return path


def composition_step(
    lcm_path: str | Path, zones_path: str | Path, id_field: str, class_codes: list[int],
    class_groups: dict[str, list[int]], composite_groups: dict[str, list[int]], output: str | Path,
) -> Path:
    """Zone composition table (class fractions, areas, group and composite
    sums, mean confidence), as R's zone_composition.csv."""
    zones = gpd.read_file(zones_path, layer="zones")
    table = zone_composition(lcm_path, zones, id_field, class_codes, class_groups, composite_groups)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(output, index=False)
    return output


def patch_areas_step(ids_path: str | Path, zones_path: str | Path, id_field: str, composite: str,
                     output: str | Path) -> Path:
    """Area of each vegetation patch of one composite within each zone
    (zonal_patch_areas()), as a CSV with a composite column first."""
    zones = gpd.read_file(zones_path, layer="zones")
    table = zonal_patch_areas(ids_path, zones, id_field)
    table.insert(0, "composite", composite)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(output, index=False)
    return output



def _write_csv(table, output: str | Path) -> Path:
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(output, index=False)
    return output


def zone_edge_step(sides_path: str | Path, ids_path: str | Path, settlement_area_path: str | Path,
                   zones_path: str | Path, id_field: str, composite: str, min_settlement_ha: list[float],
                   output: str | Path) -> Path:
    """Urban edge per zone and facing vegetation patch, for settlement
    patches of at least each S (zonal_edge_by_patch()), as a CSV with a
    composite column first."""
    zones = gpd.read_file(zones_path, layer="zones")
    table = zonal_edge_by_patch(sides_path, ids_path, settlement_area_path, zones, id_field, min_settlement_ha)
    table.insert(0, "composite", composite)
    return _write_csv(table, output)


def zone_settlement_area_step(settlement_area_path: str | Path, zones_path: str | Path, id_field: str,
                              min_settlement_ha: list[float], output: str | Path) -> Path:
    """Settlement area per zone in settlement patches of at least each S
    (zonal_settlement_area()), as a CSV. Not per composite."""
    zones = gpd.read_file(zones_path, layer="zones")
    return _write_csv(zonal_settlement_area(settlement_area_path, zones, id_field, min_settlement_ha), output)


def zone_classic_step(settlement_area_path: str | Path, distance_paths: list[str | Path],
                      large_patch_ha: list[float], zones_path: str | Path, id_field: str, composite: str,
                      reach_m: list[float], min_settlement_ha: list[float], output: str | Path) -> Path:
    """Settlement area per zone by classic level (zonal_classic_levels()), as
    a CSV with a composite column first."""
    zones = gpd.read_file(zones_path, layer="zones")
    table = zonal_classic_levels(settlement_area_path, distance_paths, large_patch_ha, zones, id_field, reach_m,
                                 min_settlement_ha)
    table.insert(0, "composite", composite)
    return _write_csv(table, output)

def _distinct_island_sets(island_layers: dict[tuple[float, float, float], str | Path], sides: pd.DataFrame,
                          pairs: pd.DataFrame | None, composite: str, island_settlement_ha: float):
    """Group island parameter sets that give the same island patches, so
    each group gets one island_<k> column and only one distance layer is
    read for it.

    Returns:
        (layers, rows): island_<k> -> distance layer of the group's first
        set; and one row per parameter set naming its column k (the
        <composite>__island_sets.csv that R reads).
    """
    distinct: dict[tuple, list[tuple]] = {}
    for params in sorted(island_layers):
        patches = tuple(island_patch_ids(sides, pairs, composite, island_settlement_ha, *params))
        distinct.setdefault(patches, []).append(params)
    layers, rows = {}, []
    for k, group in enumerate(distinct.values(), start=1):
        layers[f"island_{k}"] = island_layers[group[0]]
        rows += [{"composite": composite, "island_min_settlement_ha": island_settlement_ha,
                  "enclosure_min": e, "floor_min": f, "max_ha": m, "island_set": k} for e, f, m in group]
    return layers, rows


def level_codes_step(
    inputs: dict[str, str | Path], island_layers: dict[tuple[float, float, float], str | Path],
    sides_path: str | Path, pairs_path: str | Path | None, composite: str, island_settlement_ha: float,
    spec: LevelSpec, strip_rows: int, output: str | Path, lookup_output: str | Path, sets_output: str | Path,
    tags: dict[str, str] | None = None,
) -> Path:
    """Level codes of one composite (ukrui.levels.level_codes(); two steps
    since 2026-12-22): a uint32 raster coding each cell's combination of
    levels (NoData 0), written strip by strip, its code lookup as Parquet,
    and a CSV of the island parameter sets behind each island_<k> column.

    Args:
        inputs: read key -> single-band layer file, for every key of
            ukrui.levels.level_codes() except island_<k>, and patch_ids
            (vegetation patch ids, for the enclosing settlement setting).
        island_layers: (enclosure_min, floor_min, max_ha) -> the
            surface_distance_island layer of that set.
        sides_path, pairs_path: island tables (pairs None for no groups).
        composite, island_settlement_ha: as in ukrui.islands.island_patch_ids().
        spec: thresholds; its n_island_sets is set here.
        strip_rows: rows per strip; a multiple of 256, so each strip fills
            whole tile rows of the code raster (ukrui.io.row_writer()).
        output, lookup_output, sets_output: code raster, lookup, island sets.
        tags: provenance tags for the code raster.
    """
    sides = pd.read_csv(sides_path)
    pairs = pd.read_csv(pairs_path) if pairs_path else None
    island_paths, set_rows = _distinct_island_sets(island_layers, sides, pairs, composite, island_settlement_ha)
    paths = {**inputs, **island_paths}
    grid = check_same_grid(*(read_grid(path) for path in paths.values()))
    # Checked before any work: the writer would only refuse the second strip.
    if strip_rows % BLOCK_SIZE and strip_rows < grid.height:
        raise ValueError(f"strip_rows ({strip_rows}) must be a multiple of {BLOCK_SIZE} to write whole tile rows.")

    def read(key, row_start, row_stop):
        return read_band_rows(paths[key], None, row_start, row_stop)

    # Unreached island cells take their enclosing settlement's setting
    # (2026-12-22); islands are enclosed by settlements of island_settlement_ha.
    with row_writer(output, grid, "uint32", 0, composite, tags) as write:
        lookup = level_codes(read, grid, replace(spec, n_island_sets=len(island_paths)), strip_rows, write,
                             enclosing_ha=island_settlement_ha,
                             road_groups=road_groups(pairs, composite, island_settlement_ha))
    lookup_output = Path(lookup_output)
    lookup_output.parent.mkdir(parents=True, exist_ok=True)
    lookup.to_parquet(lookup_output, index=False, compression="zstd")
    _write_csv(pd.DataFrame(set_rows), sets_output)
    return Path(output)


def zone_level_table_step(codes_path: str | Path, lookup_path: str | Path, composite: str,
                          zones_path: str | Path, id_field: str, output: str | Path) -> Path:
    """Level table of one composite for one zone set (ukrui.levels.
    zone_level_table()) as Parquet, with a composite column first: the
    table R reads (option B, decided 2026-12-21).

    Args:
        codes_path, lookup_path: code raster and lookup from level_codes_step().
        composite: written in the table's first column.
        zones_path, id_field: zones file (layer "zones") and id column.
        output: Parquet table.
    """
    grid = read_grid(codes_path)
    zones = gpd.read_file(zones_path, layer="zones")
    lookup = pd.read_parquet(lookup_path)
    with rasterio.open(codes_path) as src:
        table = zone_level_table(RasterioRasterSource(src, 1), grid, zones, id_field, lookup)
    table.insert(0, "composite", composite)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(output, index=False, compression="zstd")
    return output


# ---- Neighbourhood layers ------------------------------------------------------
# Each reads single-band layer files written by earlier steps.


def _read_layer(path: str | Path):
    """The one band of a single-layer file, and its grid."""
    bands, grid = read_bands(path)
    if len(bands) != 1:
        raise ValueError(f"{path} has {len(bands)} bands; expected one layer.")
    return next(iter(bands.values())), grid


def surface_distance_step(
    target_path: str | Path, barrier_path: str | Path, max_distance_m: float, layer: str, output: str | Path,
    tags: dict, nodata_barrier: bool = True, block_corners: bool = True,
) -> Path:
    """Surface-spread distance to one target mask (e.g. a vegetation
    composite) around barriers (and NoData, if nodata_barrier), capped at
    max_distance_m; block_corners stops paths squeezing diagonally between
    barrier cells that touch at a corner."""
    target, target_grid = _read_layer(target_path)
    barrier, barrier_grid = _read_layer(barrier_path)
    grid = check_same_grid(target_grid, barrier_grid)
    distance = surface_distance(target, barrier, grid.cell_size, max_distance_m, nodata_barrier, block_corners)
    return write_bands(output, {layer: distance}, grid, "float32", None, tags=tags)



def surface_nearest_step(
    target_path: str | Path, barrier_path: str | Path, max_distance_m: float, layer: str, output: str | Path,
    tags: dict, nodata_barrier: bool = True, block_corners: bool = True,
) -> Path:
    """Flat index (row * width + col) of the nearest target cell by surface
    distance, capped at max_distance_m (distances.surface_nearest(); int32,
    -1 = none in reach, the file's NoData). With settlement as the target and
    the largest reach d as the cap, it gives each vegetation cell the
    settlement cell whose RUI type it takes (2026-12-21)."""
    target, target_grid = _read_layer(target_path)
    barrier, barrier_grid = _read_layer(barrier_path)
    grid = check_same_grid(target_grid, barrier_grid)
    _, nearest = surface_nearest(target, barrier, grid.cell_size, max_distance_m, nodata_barrier, block_corners)
    return write_bands(output, {layer: nearest}, grid, "int32", -1, tags=tags)

def large_patch_distance_step(
    vegetation_path: str | Path, area_path: str | Path, barrier_path: str | Path, min_ha: float,
    max_distance_m: float, layer: str, output: str | Path, tags: dict, nodata_barrier: bool = True,
    block_corners: bool = True,
) -> Path:
    """Surface distance to vegetation in patches of at least min_ha, for the
    classic interface test (src/ukrui/classic.py). Same path search as
    surface_distance_step(); max_distance_m is the largest reach d, since
    these distances are only compared with d."""
    vegetation, vegetation_grid = _read_layer(vegetation_path)
    area, area_grid = _read_layer(area_path)
    barrier, barrier_grid = _read_layer(barrier_path)
    grid = check_same_grid(check_same_grid(vegetation_grid, area_grid), barrier_grid)
    target = large_patch_mask(vegetation, area, min_ha)
    distance = surface_distance(target, barrier, grid.cell_size, max_distance_m, nodata_barrier, block_corners)
    return write_bands(output, {layer: distance}, grid, "float32", None, tags=tags)


def island_distance_step(
    vegetation_path: str | Path, ids_path: str | Path, sides_path: str | Path, pairs_path: str | Path | None,
    barrier_path: str | Path, composite: str, settlement_ha: float, enclosure_min: float, floor_min: float,
    max_ha: float, max_distance_m: float, layer: str, output: str | Path, tags: dict, nodata_barrier: bool = True,
    block_corners: bool = True,
) -> Path:
    """Surface distance to the interface island patches of one island
    parameter set (ukrui.islands.island_patch_ids), for the island reach
    test: settlement within d of an island patch is island interface. Same
    path search as surface_distance_step(); max_distance_m is the largest
    reach d. One layer per parameter set (2026-12-21) so every set can be
    used by the level table; sets giving the same patches repeat a search,
    which costs less than tracking which sets coincide in Snakemake."""
    vegetation, vegetation_grid = _read_layer(vegetation_path)
    ids, ids_grid = _read_layer(ids_path)
    barrier, barrier_grid = _read_layer(barrier_path)
    grid = check_same_grid(check_same_grid(vegetation_grid, ids_grid), barrier_grid)
    sides = pd.read_csv(sides_path)
    pairs = pd.read_csv(pairs_path) if pairs_path else None
    islands = island_patch_ids(sides, pairs, composite, settlement_ha, enclosure_min, floor_min, max_ha)
    # Patch ids are NaN off patches; vegetation NoData stays NoData.
    is_island = np.isin(np.nan_to_num(ids, nan=0).astype(np.int64), islands) & (vegetation == 1)
    target = is_island.astype(np.uint8)
    target[vegetation == MASK_NODATA] = MASK_NODATA
    distance = surface_distance(target, barrier, grid.cell_size, max_distance_m, nodata_barrier, block_corners)
    return write_bands(output, {layer: distance}, grid, "float32", None, tags=tags)


def straight_distance_step(target_path: str | Path, layer: str, output: str | Path, tags: dict) -> Path:
    """Straight-line distance to one target mask (e.g. an ember set)."""
    target, grid = _read_layer(target_path)
    return write_bands(output, {layer: straight_distance(target, grid.cell_size)}, grid, "float32", None, tags=tags)


def focal_share_step(mask_path: str | Path, radius_m: float, layer: str, output: str | Path, tags: dict) -> Path:
    """Share of one mask's set (e.g. a vegetation composite, or LCM Urban)
    among the valid cells of a circular window of radius_m around each cell:
    float32, NaN on NoData cells. NoData is left out of the denominator,
    barrier cells kept in (decided 2026-12-01).

    Each job counts its window's valid cells again rather than sharing them
    across masks (as focal_shares() does in one process): a few seconds per
    layer, in exchange for one job per mask and radius running in parallel."""
    mask, grid = _read_layer(mask_path)
    share = focal_share(mask, focal_window(radius_m, grid.cell_size))
    return write_bands(output, {layer: share}, grid, "float32", None, tags=tags)


def focal_valid_fraction_step(mask_path: str | Path, radius_m: float, layer: str, output: str | Path,
                              tags: dict) -> Path:
    """Fraction of the radius_m window that is valid (not NoData, not
    beyond the raster edge), for flagging cells whose focal share rests on
    few cells. The same for every mask from one LCM raster, so it is built
    once per radius, from any one mask. float32, NaN on NoData cells."""
    mask, grid = _read_layer(mask_path)
    fraction = focal_valid_fraction(mask, focal_window(radius_m, grid.cell_size))
    return write_bands(output, {layer: fraction}, grid, "float32", None, tags=tags)


def roads_step(
    built_path: str | Path, tiles_dir: str | Path, tile_pattern: str, selection: dict[str, list[str] | None],
    footprint_half_width_m: float, closing_radius_m: float, ribbon_distance_m: float, ribbon_share: float,
    built_output: str | Path, road_output: str | Path, tags: dict,
) -> tuple[Path, Path]:
    """Split the LCM built mask into settlement built land and road
    (ukrui.roads.relabel_built()), reading the selected OS Open Roads
    centrelines over the mask's extent. Writes both as uint8 masks
    (1 / 0 / 255); settlements are then formed from the built output."""
    built, grid = _read_layer(built_path)
    links = read_road_links(tiles_dir, _bounds(grid), selection, pattern=tile_pattern)
    masks = relabel_built(
        built, road_footprint(links, grid, footprint_half_width_m), centreline_distance(links, grid),
        grid.cell_size, closing_radius_m, ribbon_distance_m, ribbon_share,
    )
    built_file = write_bands(built_output, {"built": masks["built"]}, grid, "uint8", MASK_NODATA, tags=tags)
    road_file = write_bands(road_output, {"road": masks["road"]}, grid, "uint8", MASK_NODATA, tags=tags)
    return built_file, road_file


def road_lines_step(reference_path: str | Path, tiles_dir: str | Path, tile_pattern: str,
                    selection: dict[str, list[str] | None], output: str | Path, tags: dict) -> Path:
    """Barrier road lines (ukrui.roads.road_lines()) on the grid of a
    reference mask, as a uint8 mask: 1 on a line, 0 other valid cells, 255
    where the reference is NoData."""
    reference, grid = _read_layer(reference_path)
    links = read_road_links(tiles_dir, _bounds(grid), selection, pattern=tile_pattern)
    lines = road_lines(links, grid).astype(np.uint8)
    lines[reference == MASK_NODATA] = MASK_NODATA
    return write_bands(output, {"barrier_line": lines}, grid, "uint8", MASK_NODATA, tags=tags)


def _bounds(grid) -> tuple[float, float, float, float]:
    """(left, bottom, right, top) of a grid."""
    left, top = grid.transform.c, grid.transform.f
    return left, top - grid.height * grid.cell_size, left + grid.width * grid.cell_size, top


def _settlement_ids(built: np.ndarray, grid, water_path: str | Path | None, water_bridge_m: float,
                    directions: int) -> tuple[np.ndarray, int]:
    """Settlement patch ids of built cells, joined across water gaps up to
    water_bridge_m (decided 2026-12-21; settlements.water_bridges()). Without a
    water layer, or with water_bridge_m 0, patches are not joined. Used by
    every step that sizes settlements, so all size rules see the same places."""
    if water_path is None or water_bridge_m == 0:
        return settlement_patch_ids(built, None, directions)
    water, water_grid = _read_layer(water_path)
    check_same_grid(grid, water_grid)
    bridge = water_bridges(built, water == 1, water_bridge_radius_cells(water_bridge_m, grid.cell_size))
    del water
    return settlement_patch_ids(built, bridge, directions)


def settlement_step(built_path: str | Path, min_settlement_ha: float, layer: str, output: str | Path,
                    tags: dict, road_lines_path: str | Path | None = None, water_path: str | Path | None = None,
                    water_bridge_m: float = 0, directions: int = 8) -> Path:
    """Settlement mask for one minimum size. Each size relabels the built
    patches (a few seconds even for England), so sizes run in parallel.

    With road_lines_path, cells on barrier road lines are taken out of
    settlement after the size filter, so a road never splits a settlement
    or changes its size, and settlement and barrier stay disjoint (as
    vegetation_enclosure() requires). With water_path (a water mask) and
    water_bridge_m > 0, patches are joined across narrow water first
    (_settlement_ids())."""
    built, grid = _read_layer(built_path)
    ids, n = _settlement_ids(built, grid, water_path, water_bridge_m, directions)
    settlement = threshold_settlement(built, ids, patch_area_by_id(ids, n, grid.cell_area_ha), min_settlement_ha)
    del ids
    if road_lines_path is not None:
        settlement = _with_road_lines(settlement, grid, road_lines_path, 0)
    return write_bands(output, {layer: settlement}, grid, "uint8", MASK_NODATA, tags=tags)


def settlement_area_step(built_path: str | Path, layer: str, output: str | Path, tags: dict,
                         road_lines_path: str | Path | None = None, directions: int = 8,
                         water_path: str | Path | None = None, water_bridge_m: float = 0) -> Path:
    """Area in ha of the settlement patch each built cell belongs to
    (float32, NaN off built cells), for size rules applied per cell: the
    classic minimum settlement size (20, 50, 100 ha) and the zone tables
    (decided 2026-12-21, wiki RUI definition).

    Patches are built patches before barrier road lines are taken out, as
    for the settlement masks (settlement_step) and the isolated rule, so a
    road never splits a settlement or changes its size; cells on the road
    lines are then set to NaN, as they are not settlement. Built patches of
    any size get their area: the 0.4 ha minimum is applied by whoever reads
    the layer. Patches joined across narrow water (water_path,
    water_bridge_m; _settlement_ids()) get the area of the whole joined
    settlement, bridges adding none."""
    built, grid = _read_layer(built_path)
    ids, n = _settlement_ids(built, grid, water_path, water_bridge_m, directions)
    area = patch_area(ids, n, grid.cell_area_ha)
    del ids
    if road_lines_path is not None:
        lines, lines_grid = _read_layer(road_lines_path)
        check_same_grid(grid, lines_grid)
        area[lines == 1] = np.nan
    return write_bands(output, {layer: area}, grid, "float32", None, tags=tags)



def isolation_step(built_path: str | Path, min_ha: float, small_ha: float, town_ha: float, layer: str,
                   output: str | Path, tags: dict, road_lines_path: str | Path | None = None,
                   directions: int = 8, water_path: str | Path | None = None, water_bridge_m: float = 0) -> Path:
    """Straight-line distance in metres from each small settlement (min_ha up
    to small_ha) to the nearest town of at least town_ha, on its cells
    (isolated.isolation_layers(); float32, NaN elsewhere). The isolated test
    for any distance is then layer > distance (decided 2026-12-21).

    Settlements are built patches before barrier road lines are taken out,
    as in settlement_area_step(), so a road does not split a place; road
    line cells are then NaN. Settlements are joined across narrow water
    (water_path, water_bridge_m) for both the small places and the towns."""
    built, grid = _read_layer(built_path)
    ids, _ = _settlement_ids(built, grid, water_path, water_bridge_m, directions)
    distance = isolation_layers(ids, grid.cell_size, min_ha, small_ha, [town_ha])[f"town_{town_ha:g}ha"]
    del ids
    if road_lines_path is not None:
        lines, lines_grid = _read_layer(road_lines_path)
        check_same_grid(grid, lines_grid)
        distance[lines == 1] = np.nan
    return write_bands(output, {layer: distance}, grid, "float32", None, tags=tags)


def edge_ratio_step(settlement_path: str | Path, vegetation_path: str | Path, radius_m: float, layer: str,
                    output: str | Path, tags: dict) -> Path:
    """Edge ratio (edge_ratio.edge_ratio()) at one window radius: the intermix
    measure beside the focal vegetation share."""
    settlement, grid = _read_layer(settlement_path)
    vegetation, vegetation_grid = _read_layer(vegetation_path)
    check_same_grid(grid, vegetation_grid)
    ratio = edge_ratio(settlement, vegetation, [radius_m], grid.cell_size)[focal_radius_name(radius_m)]
    return write_bands(output, {layer: ratio}, grid, "float32", None, tags=tags)

def vegetation_patches_step(
    mask_path: str | Path, layer: str, ids_output: str | Path, area_output: str | Path, tags: dict,
    barrier_path: str | Path | None = None, nodata_barrier: bool = True,
) -> tuple[Path, Path]:
    """Patch ids (uint32, 0 = not a patch) and patch area in ha (float32,
    NaN off patches) for one vegetation composite. Ids are 1..n in
    labelling order, so later steps recover n as the largest id.

    With barrier_path, patches follow the corner rule (config
    block_barrier_corners): cells touching only at a corner are not joined
    when both cells beside them are barrier (NoData too if nodata_barrier),
    as in the surface-distance path search."""
    mask, grid = _read_layer(mask_path)
    corner_barrier = None
    if barrier_path is not None:
        barrier, barrier_grid = _read_layer(barrier_path)
        check_same_grid(grid, barrier_grid)
        corner_barrier = barrier == 1
        if nodata_barrier:
            corner_barrier |= barrier == MASK_NODATA
    ids, n = patch_ids(mask, corner_barrier=corner_barrier)
    ids_path = write_bands(ids_output, {layer: ids}, grid, "uint32", 0, tags=tags)
    area_path = write_bands(area_output, {layer: patch_area(ids, n, grid.cell_area_ha)}, grid, "float32", None,
                            tags=tags)
    return ids_path, area_path


def _read_patch_ids(path: str | Path):
    ids, grid = _read_layer(path)
    ids = ids.astype(np.int32, copy=False)  # the patch functions take int32 ids
    return ids, int(ids.max()), grid


def enclosure_step(
    ids_path: str | Path, settlement_path: str | Path, barrier_path: str | Path, layer: str,
    output: str | Path, tags: dict, sides_output: str | Path | None = None,
    table_columns: dict | None = None, built_path: str | Path | None = None,
    road_paths: list[str | Path] | None = None, road_across_m: float = 100,
    pairs_output: str | Path | None = None,
) -> Path:
    """Enclosure of each vegetation patch by settlement of one minimum size.

    With sides_output, also writes the island table: one row per patch with
    patch_id, area_ha and its perimeter sides by what lies beyond them
    (settlement_sides, minor_built_sides, other_sides, barrier_sides,
    road_vegetation_sides; perimeter_sides_by_id()). With pairs_output,
    also writes the road pair table: road_vegetation sides by the patch
    seen across the road (patch_id, across_patch_id, sides), for the
    island rule's second pass (ukrui.islands). With built_path (all built land), built land
    that is not settlement is counted as minor_built (still open land in
    enclosure). With road_paths (major-road layers: roads barrier_line and
    road), a side facing a road counts as what lies straight across it,
    looking up to road_across_m (perimeter_sides_by_id()). Both tables are
    preceded by table_columns (e.g. composite and min_settlement_ha). The
    island rules (enclosure threshold, minimum settlement share of the
    whole perimeter, max_island_ha, two passes) are applied to them by
    ukrui.islands. The enclosure raster counts road_vegetation sides as
    open land."""
    ids, n, ids_grid = _read_patch_ids(ids_path)
    settlement, settlement_grid = _read_layer(settlement_path)
    barrier, barrier_grid = _read_layer(barrier_path)
    grid = check_same_grid(ids_grid, settlement_grid, barrier_grid)
    built = None
    if built_path is not None:
        built, built_grid = _read_layer(built_path)
        check_same_grid(grid, built_grid)
    road = None
    if road_paths:
        road = np.zeros(ids.shape, dtype=np.uint8)
        for road_path in road_paths:
            values, road_grid = _read_layer(road_path)
            check_same_grid(grid, road_grid)
            road[values == 1] = 1
    across_cells = int(road_across_m // grid.cell_size)
    sides, pairs = perimeter_sides_by_id(ids, n, settlement, barrier, built, road, across_cells,
                                         return_road_pairs=True)
    enclosure = enclosure_from_sides(sides).astype(np.float32)[ids]
    path = write_bands(output, {layer: enclosure}, grid, "float32", None, tags=tags)
    if sides_output is not None:
        table = pd.DataFrame({
            **{name: value for name, value in (table_columns or {}).items()},
            "patch_id": np.arange(1, n + 1, dtype=np.int32),
            "area_ha": patch_area_by_id(ids, n, grid.cell_area_ha)[1:],
            **{f"{name}_sides": counts[1:] for name, counts in sides.items()},
        })
        sides_output = Path(sides_output)
        sides_output.parent.mkdir(parents=True, exist_ok=True)
        table.to_csv(sides_output, index=False)
    if pairs_output is not None:
        pairs = pd.DataFrame({**{name: value for name, value in (table_columns or {}).items()}, **pairs})
        pairs_output = Path(pairs_output)
        pairs_output.parent.mkdir(parents=True, exist_ok=True)
        pairs.to_csv(pairs_output, index=False)
    return path


def concat_tables_step(tables: list[str | Path], output: str | Path) -> Path:
    """One CSV from several with the same columns (e.g. the island tables of
    every composite and settlement size)."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    pd.concat([pd.read_csv(path) for path in tables], ignore_index=True).to_csv(output, index=False)
    return output


def edge_step(
    settlement_path: str | Path, area_path: str | Path, ids_path: str | Path, layer: str,
    sides_output: str | Path, largest_output: str | Path, patch_id_output: str | Path, tags: dict,
) -> tuple[Path, Path, Path]:
    """Urban edge of settlement of one minimum size against one vegetation
    composite: vegetation-facing sides per settlement cell (uint8, 255
    NoData), the largest touching patch's area in ha (float32, NaN where no
    vegetation side) and that patch's id (int32, 0 where no vegetation
    side; added 2026-12-21 so edge can be summed per vegetation patch)."""
    settlement, settlement_grid = _read_layer(settlement_path)
    area, area_grid = _read_layer(area_path)
    ids, _, ids_grid = _read_patch_ids(ids_path)
    grid = check_same_grid(check_same_grid(settlement_grid, area_grid), ids_grid)
    sides, largest = urban_edge(settlement, area)
    sides_path = write_bands(sides_output, {layer: sides}, grid, "uint8", MASK_NODATA, tags=tags)
    largest_path = write_bands(largest_output, {layer: largest}, grid, "float32", None, tags=tags)
    del sides, largest  # England: free 3 GB before the patch id pass
    touching = touching_patch_id(settlement, area, ids)
    patch_id_path = write_bands(patch_id_output, {layer: touching}, grid, "int32", 0, tags=tags)
    return sides_path, largest_path, patch_id_path


def labels_step(ids_path: str | Path, lcm_path: str | Path, class_groups: dict[str, list[int]],
                output: str | Path) -> Path:
    """Class-group shares of each patch of one composite (the patch labels),
    as a CSV with patch_id and one column per group."""
    ids, n, ids_grid = _read_patch_ids(ids_path)
    lcm, lcm_grid = read_bands(lcm_path, ["class"])
    check_same_grid(ids_grid, lcm_grid)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    patch_class_shares(ids, n, lcm["class"], class_groups).to_csv(output, index=False)
    return output


def combine_labels_step(labels: dict[str, str | Path], output: str | Path) -> Path:
    """One labels table for all composites, with a composite column first,
    as R's vegetation_patch_labels."""
    table = pd.concat(
        [pd.read_csv(path).assign(composite=name) for name, path in labels.items()], ignore_index=True
    )
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    table[["composite", *table.columns.drop("composite")]].to_csv(output, index=False)
    return output
