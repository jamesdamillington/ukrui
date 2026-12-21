"""Level table for zone summaries (option B, decided 2026-12-21; wiki
Pipeline and roadmap, zone summaries).

Every relevant cell is coded once by the level each RUI test reaches: how
many of the swept thresholds it passes. Per zone, the table gives the area
of cells with each combination of levels, so R can apply type order
(island, isolated, intermix, classic) for any definition from one table,
with no raster written per definition.

Settlement cells carry their own levels. Vegetation cells carry the levels
of their nearest settlement cell (ukrui.distances.surface_nearest), since
a vegetation cell in reach takes that cell's RUI type, plus their own reach
and island-patch flags.

Large rasters are processed in horizontal strips. Zone areas are additive
across strips (exactextract coverage fractions are geometric), so strip
tables are summed afterwards. Nearest settlement cells lie within the
largest surface reach, so a strip is read with a halo of that many rows.

Codes used in level columns besides counts:
    TOO_LARGE      town level of a settlement too large to be isolated
    NO_SETTLEMENT  vegetation cell with no settlement cell in reach
"""

import math
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import pandas as pd
from affine import Affine
from exactextract import exact_extract

from ukrui.io import Grid
from ukrui.zonal import _check_same_crs_grid, _numpy_source

TOO_LARGE = 254
NO_SETTLEMENT = 255


def count_met(values: np.ndarray, thresholds: list[float], above: bool = False) -> np.ndarray:
    """How many thresholds each value meets, as uint8.

    Distances (above=False) meet a threshold d when value <= d, so the
    level is the number of reach values d within which the target lies.
    Shares, ratios and sizes (above=True) meet t when value >= t. NaN
    meets none, so it gives level 0.
    """
    values = np.asarray(values, dtype=np.float64)
    met = np.zeros(values.shape, dtype=np.uint8)
    for t in thresholds:
        met += (values >= t) if above else (values <= t)  # NaN compares False
    return met


def town_level(distance: np.ndarray, distance_m: list[float]) -> np.ndarray:
    """Isolation level of settlement cells: how many distance thresholds
    the nearest town lies strictly beyond (isolated means distance >
    threshold, as ukrui.isolated.isolated_cells). NaN (settlement too large
    to be isolated, or not settlement) gives TOO_LARGE; callers keep only
    settlement cells, so it means too large there."""
    level = np.zeros(distance.shape, dtype=np.uint8)
    for d in distance_m:
        level += distance > d
    return np.where(np.isnan(distance), TOO_LARGE, level).astype(np.uint8)


@dataclass(frozen=True)
class Strip:
    """Rows of one strip: the core rows it summarises, and the rows read
    (core plus halo, clipped to the raster)."""

    core_start: int
    core_stop: int
    read_start: int
    read_stop: int

    @property
    def core(self) -> slice:
        """The core rows within the rows read."""
        return slice(self.core_start - self.read_start, self.core_stop - self.read_start)


def strips(height: int, strip_rows: int, halo_rows: int) -> list[Strip]:
    """Split height rows into strips of at most strip_rows core rows, each
    read with halo_rows extra rows above and below."""
    if strip_rows < 1 or halo_rows < 0:
        raise ValueError("strip_rows must be >= 1 and halo_rows >= 0.")
    return [
        Strip(start, min(start + strip_rows, height), max(start - halo_rows, 0), min(start + strip_rows + halo_rows, height))
        for start in range(0, height, strip_rows)
    ]


def halo_rows(max_reach_m: float, cell_size: float) -> int:
    """Rows a nearest settlement cell can lie from a cell. The path search
    (ukrui.distances) steps only to the 8 neighbours, each step moving at
    most one row and costing at least cell_size, so a path of at most
    max_reach_m spans at most max_reach_m / cell_size rows. max_reach_m must
    be the cap the nearest_settlement layer was built with."""
    return math.ceil(max_reach_m / cell_size)


def strip_grid(grid: Grid, row_start: int, rows: int) -> Grid:
    """The grid of rows row_start to row_start + rows of grid."""
    return Grid(width=grid.width, height=rows, transform=grid.transform @ Affine.translation(0, row_start),
                crs=grid.crs)


def nearest_levels(
    levels: dict[str, np.ndarray], nearest: np.ndarray, has_source: np.ndarray, read_start: int, width: int,
) -> dict[str, np.ndarray]:
    """Levels of each cell's nearest settlement cell.

    Args:
        levels: name -> settlement levels over the rows read (2D).
        nearest: flat index of the nearest settlement cell in the whole
            raster (nearest_settlement layer; -1 if none), over any rows
            within the rows read.
        has_source: same shape as nearest; cells to look up (e.g.
            vegetation with settlement within the largest reach).
        read_start: first row of the rows read, in the whole raster.
        width: raster width in cells.

    Returns:
        name -> uint8 array shaped like nearest, NO_SETTLEMENT where
        has_source is False or there is no nearest cell.
    """
    has_source = has_source & (nearest >= 0)
    local = np.where(has_source, nearest.astype(np.int64) - read_start * width, 0)
    n = next(iter(levels.values())).size
    if has_source.any() and (local[has_source].min() < 0 or local[has_source].max() >= n):
        raise ValueError("A nearest settlement cell lies outside the rows read: the halo is too small.")
    return {name: np.where(has_source, values.ravel()[local], NO_SETTLEMENT).astype(np.uint8)
            for name, values in levels.items()}


def level_combination_areas(
    columns: dict[str, np.ndarray], include: np.ndarray, grid: Grid, zones: gpd.GeoDataFrame, id_field: str,
) -> pd.DataFrame:
    """Area of each combination of levels within each zone.

    Args:
        columns: name -> 2D level array (uint8) on grid.
        include: 2D bool, the cells to summarise.
        grid: the arrays' grid (a strip's grid for a strip).
        zones: zone polygons in grid's CRS.
        id_field: zone id column.

    Returns:
        DataFrame: id_field, one column per level, area_ha (cells weighted
        by the share of each cell inside the zone). Combinations absent
        from a zone get no row.
    """
    _check_same_crs_grid(grid, zones)
    names = list(columns)
    table = pd.DataFrame({name: columns[name][include] for name in names})
    if table.empty:
        return pd.DataFrame(columns=[id_field, *names, "area_ha"])
    # Number each distinct combination from 1; 0 marks cells left out.
    combination = table.groupby(names, sort=False).ngroup().to_numpy() + 1
    ids = np.zeros(include.shape, dtype=np.int32)
    ids[include] = combination
    lookup = table.assign(combination=combination).drop_duplicates("combination").set_index("combination")

    # Only zones that overlap the grid: exactextract visits every zone given.
    t = grid.transform
    nearby = zones.cx[t.c:t.c + grid.width * t.a, t.f + grid.height * t.e:t.f]
    if nearby.empty:
        return pd.DataFrame(columns=[id_field, *names, "area_ha"])
    extracted = exact_extract(_numpy_source(ids, grid, "levels", nodata=0), nearby, ["count", "unique", "frac"],
                              include_cols=[id_field], output="pandas")
    long = extracted[[id_field, "unique", "frac", "count"]].explode(["unique", "frac"]).dropna(subset=["unique"])
    found = lookup.loc[long["unique"].astype(int).to_numpy()].reset_index(drop=True)
    found.insert(0, id_field, long[id_field].to_numpy())
    found["area_ha"] = (long["frac"].astype(float) * long["count"].astype(float) * grid.cell_area_ha).to_numpy()
    return found


def sum_strips(tables: list[pd.DataFrame], id_field: str) -> pd.DataFrame:
    """Sum strip tables: a zone crossing strips gets one row per combination."""
    tables = [t for t in tables if not t.empty]
    if not tables:
        raise ValueError("No strip has any cells to summarise.")
    combined = pd.concat(tables, ignore_index=True)
    keys = [c for c in combined.columns if c != "area_ha"]
    return combined.groupby(keys, as_index=False, sort=True)["area_ha"].sum()
