"""Memory estimates for Snakemake rules (resources: mem_mb), so that
`snakemake --resources mem_mb=<limit>` runs as many jobs at once as fit.

Rough linear fits to two runs, peak memory per job (Snakemake benchmarks,
2026-12-14): London SE (8860 x 5985 = 53M cells) on the laptop and England
(23321 x 26489 = 618M cells) on the local workstation. They err high, as a
job that needs more than its estimate can still exhaust memory. Refit if a
step changes or a new run exceeds its estimate (compare the benchmark files
in outputs/logs/benchmarks/<run>/ with these).
"""

import math


def clip_shape(bounds: tuple[float, float, float, float], buffer_m: float, cell_size: float) -> tuple[int, int]:
    """Rows and columns of the clip of a study area: its bounding box plus
    the buffer, snapped outwards to whole cells (the clip is a bounding-box
    crop). An upper bound if the source grid is offset from the bounds."""
    xmin, ymin, xmax, ymax = bounds
    columns = math.ceil((xmax - xmin + 2 * buffer_m) / cell_size) + 1
    rows = math.ceil((ymax - ymin + 2 * buffer_m) / cell_size) + 1
    return rows, columns


def clip_cells(bounds: tuple[float, float, float, float], buffer_m: float, cell_size: float) -> int:
    """Cells in the clip of a study area (clip_shape())."""
    rows, columns = clip_shape(bounds, buffer_m, cell_size)
    return rows * columns


def layer_mem_mb(cells: int) -> int:
    """Raster layer jobs (clip, masks, distances, settlements, patches,
    enclosure, labels): 1.5 GB plus 16 bytes per cell. Measured: London SE
    0.9-2.0 GB, England 7.3-10.6 GB (clip the largest)."""
    return math.ceil(1500 + 16 * cells / 1e6)


def focal_mem_mb(cells: int) -> int:
    """Focal share, valid-fraction and urban edge jobs: 1.5 GB plus 24
    bytes per cell (edge: London SE up to 1.3 GB, England 13.2 GB, as focal share).
    Each holds the mask, int32 row totals and window counts for the valid
    cells and the set, and the share in float64 then float32: about 21
    bytes per cell, more than layer_mem_mb() allows. Measured 2026-12-14:
    London SE 0.8-1.3 GB, England 10.3-13.2 GB (estimate 16.3 GB)."""
    return math.ceil(1500 + 24 * cells / 1e6)


def edge_mem_mb(cells: int) -> int:
    """Urban edge jobs: 1.5 GB plus 36 bytes per cell. Since 2026-12-21 the
    job also finds the largest touching patch's id (edges.touching_patch_id):
    it holds the settlement mask, float32 patch area, int32 patch ids, and
    float32/int32 best and neighbour arrays. Measured 2026-12-21: London SE
    1.93 GB (was 1.3 GB, when edge used focal_mem_mb()); about 29 bytes per
    cell above a 0.4 GB base, so England is expected near 18.5 GB. 36 bytes
    leaves room until England is measured."""
    return math.ceil(1500 + 36 * cells / 1e6)



def zone_edge_mem_mb(cells: int) -> int:
    """Zone edge and settlement area tables (zonal_edge_by_patch,
    zonal_settlement_area): 1.5 GB plus 40 bytes per cell. They read whole
    layers (uint8 sides, int32 ids, float32 settlement area) and pass float64
    sides and int32 ids to exactextract from memory. Measured 2026-12-21:
    London SE 2.4 GB (both tables in one process); England not yet."""
    return math.ceil(1500 + 40 * cells / 1e6)


def zone_classic_mem_mb(cells: int) -> int:
    """Zone classic levels (zonal_classic_levels): 1.5 GB plus 56 bytes per
    cell, for one float32 distance layer per L (four), the settlement area
    and one uint8 level raster per d (seven) held for one exactextract pass.
    Measured 2026-12-21: London SE 3.3 GB; England not yet (estimate
    36 GB, so classic jobs run about one at a time there)."""
    return math.ceil(1500 + 56 * cells / 1e6)

def roads_mem_mb(cells: int) -> int:
    """Roads relabelling (ukrui.roads): 1.5 GB plus 20 bytes per cell. It
    holds the float64 centreline distance and the EDT's temporaries, int32
    patch and hole labels, the padded closing and several boolean masks.
    Measured 2026-12-15: London SE 2.1 GB, England 13.3 GB (estimate
    13.9 GB). The road lines job is a layer job (England 2.3 GB)."""
    return math.ceil(1500 + 20 * cells / 1e6)


def composition_mem_mb(cells: int) -> int:
    """Zone composition (exactextract reads the raster in blocks): 1 GB plus
    1.6 bytes per cell. Measured: London SE 0.6 GB, England 1.9 GB."""
    return math.ceil(1000 + 1.6 * cells / 1e6)


def study_area_mem_mb(boundary_file_bytes: int) -> int:
    """Dissolving and buffering the study area, which depends on how
    detailed the boundaries are, not on cells: 4.3 GB plus 620 MB per MB
    of boundary file. Measured: London SE (5.4 MB shapefile) about 7.5 GB,
    England FRS areas (29.4 MB) 22.4 GB."""
    return math.ceil(4300 + 620 * boundary_file_bytes / 1e6)


def level_codes_mem_mb(rows: int, columns: int, strip_rows: int, halo_rows: int) -> int:
    """Level codes (ukrui.levels.level_codes), one composite, read in
    strips: 1.5 GB plus 350 bytes per cell of a strip and its halo (uint8
    level columns for every test and island set, one float32 input at a
    time, the table of included cells).
    Measured for the one-step level table it replaced (2026-12-21/22):
    London SE (2,040 x 8,860-cell strips) 1.9-3.4 GB, about 120 bytes per
    strip cell; England (2,040 x 26,489) 20.5 GB for veg_all, about 350
    bytes per strip cell, so 350 is used until the two-step levels are
    measured (they leave out the exactextract pass)."""
    strip_cells = min(rows, strip_rows + 2 * halo_rows) * columns
    return math.ceil(1500 + 350 * strip_cells / 1e6)


def zone_level_table_mem_mb() -> int:
    """Zone level table (ukrui.levels.zone_level_table), one composite and
    zone set: exactextract reads the code raster a window at a time, so
    memory follows the output table, not the raster. A flat 8 GB until
    measured on London SE and England (2026-12-22)."""
    return 8000
