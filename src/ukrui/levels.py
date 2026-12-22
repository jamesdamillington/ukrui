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

Strips and halos. Holding every level column for every cell at once takes
about 120 bytes a cell on London SE (measured 2026-12-21; England's strips
took about 350, which resources.level_codes_mem_mb() allows): about
74-124 GB for England, beyond the 64 GB workstation, and 6-11 GB for
London SE, most of the 15 GB laptop. So the raster is processed in
horizontal strips of strip_rows rows (its core rows), and memory grows
with the strip, not the raster. Each core cell is coded or summed exactly
once, so results do not depend on the strip size. A vegetation cell,
though, takes the levels of its nearest settlement cell, which may lie in
the strip above or below. That cell is at most the
largest surface reach d away, so at most halo_rows() rows away (one row
per step of the path search). Each strip is therefore read with that many
extra rows above and below its core: the halo. Halo rows supply levels for
lookups only; they are never coded or summed themselves, as they are the
core of the neighbouring strip. Zone areas are additive across strips
(exactextract coverage fractions are geometric), so strip tables are
summed afterwards.

Two steps since 2026-12-22 (wiki Pipeline and roadmap, zone sets), so a
new zone set does not repeat the level work: level_codes() codes every
cell once by its combination of levels (a global code, the same across all
strips, written as a raster) with a lookup table from code to levels;
zone_level_table() sums that raster into any zones. level_table(), which
does both per strip, is kept until the two-step tables are checked against
it on London SE and England, then deleted.

Codes used in level columns besides counts:
    TOO_LARGE      town level of a settlement of at least the town size (itself
                   a town, so near; since 2026-12-22 the isolation layer
                   measures every smaller settlement, for the setting axis)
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
    threshold, as ukrui.isolated.isolated_cells). NaN (a settlement of at
    least the town size, or not settlement) gives TOO_LARGE; callers keep
    only settlement cells, so it means "itself a town" there. Whether a
    settlement is small enough to be isolated is the size level's test."""
    level = np.zeros(distance.shape, dtype=np.uint8)
    for d in distance_m:
        level += distance > d
    return np.where(np.isnan(distance), TOO_LARGE, level).astype(np.uint8)


@dataclass(frozen=True)
class Strip:
    """Rows of one strip: the core rows it codes or summarises, and the rows
    read (core plus the halo above and below, clipped to the raster). Halo
    rows are read only so a cell's nearest settlement cell can be looked up
    when it lies just beyond the core (module docstring)."""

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


@dataclass(frozen=True)
class LevelSpec:
    """Thresholds swept for each test; the level columns count how many a
    cell passes. Lists must be in increasing order.

    reach_m: surface reach values d.
    large_patch_ha: classic minimum vegetation patch sizes L above 0 (L = 0,
        any patch, is column reach_L0).
    size_ha: settlement size thresholds (config.size_levels_ha(): classic
        minimum sizes S, isolated maximum size and setting size cuts; one
        column, size, serves all three, decided 2026-12-22).
    town_ha: isolated town sizes, each with its own column.
    town_distance_m: isolated distances from a town.
    nearby_ha, nearby_distance_m: the optional nearby-settlement condition
        (column nearby_far: 1 if no settlement of nearby_ha lies within
        nearby_distance_m). nearby_ha must be one of town_ha.
    share_min, ratio_min: intermix vegetation share and edge ratio.
    n_island_sets: distinct island sets, columns island_1 ... island_n.
    """

    reach_m: list[float]
    large_patch_ha: list[float]
    size_ha: list[float]
    town_ha: list[float]
    town_distance_m: list[float]
    nearby_ha: float
    nearby_distance_m: float
    share_min: list[float]
    ratio_min: list[float]
    n_island_sets: int

    def settlement_columns(self) -> list[str]:
        """Level columns of settlement cells, in table order."""
        return [
            "reach_L0", *[f"reach_L{L:g}" for L in self.large_patch_ha], "size",
            *[f"town_{t:g}ha" for t in self.town_ha], "nearby_far", "share", "ratio",
            *[f"island_{k}" for k in range(1, self.n_island_sets + 1)],
        ]

    def setting_columns(self) -> list[str]:
        """Settlement columns that are the same on every cell of a
        settlement patch: what the setting axis reads (size class and
        remoteness)."""
        return ["size", *[f"town_{t:g}ha" for t in self.town_ha], "nearby_far"]

    def vegetation_columns(self) -> list[str]:
        """Columns only vegetation cells have: their own reach and island flags."""
        return ["veg_reach", *[f"in_island_{k}" for k in range(1, self.n_island_sets + 1)]]


def setting_levels(read, row_start: int, row_stop: int, spec: LevelSpec) -> dict[str, np.ndarray]:
    """The settlement columns that describe a settlement patch as a whole
    (spec.setting_columns(): size and town levels and nearby_far), over rows
    row_start to row_stop. Every cell of a settlement patch has the same
    values, as patch area and town distances are per patch."""
    def rows(key):
        return read(key, row_start, row_stop)

    levels = {"size": count_met(rows("settlement_area"), spec.size_ha, above=True)}
    for t in spec.town_ha:
        distance = rows(f"town_{t:g}ha")
        levels[f"town_{t:g}ha"] = town_level(distance, spec.town_distance_m)
        if t == spec.nearby_ha:
            # At least the distance, as ukrui.isolated.isolated_cells.
            levels["nearby_far"] = count_met(distance, [spec.nearby_distance_m], above=True)
    if "nearby_far" not in levels:
        raise ValueError("nearby_ha must be one of town_ha.")
    return levels


def settlement_levels(read, row_start: int, row_stop: int, spec: LevelSpec) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Level columns of settlement cells over rows row_start to row_stop.

    read(key, row_start, row_stop) returns rows of one input; keys:
    settlement (mask), distance_L0 and distance_L<L> (surface distance to
    vegetation patches of any size and of at least L), settlement_area,
    town_<T>ha (distance to the nearest town on small settlements), share,
    ratio, island_<k> (surface distance to island set k).

    Returns:
        (levels, is_settlement): name -> uint8 levels, and the settlement
        cells within the largest d of any vegetation (the cells that can
        have an RUI type; levels elsewhere are meaningless).
    """
    def rows(key):
        return read(key, row_start, row_stop)

    levels = {"reach_L0": count_met(rows("distance_L0"), spec.reach_m)}
    for L in spec.large_patch_ha:
        levels[f"reach_L{L:g}"] = count_met(rows(f"distance_L{L:g}"), spec.reach_m)
    levels.update(setting_levels(read, row_start, row_stop, spec))
    levels["share"] = count_met(rows("share"), spec.share_min, above=True)
    levels["ratio"] = count_met(rows("ratio"), spec.ratio_min, above=True)
    for k in range(1, spec.n_island_sets + 1):
        levels[f"island_{k}"] = count_met(rows(f"island_{k}"), spec.reach_m)
    is_settlement = (rows("settlement") == 1) & (levels["reach_L0"] > 0)
    return {name: levels[name] for name in spec.settlement_columns()}, is_settlement


def vegetation_levels(read, row_start: int, row_stop: int, spec: LevelSpec) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Columns of vegetation cells' own: veg_reach (reach values d within
    which settlement lies) and in_island_<k> (in an island patch of set k:
    distance 0 to it). Keys read as settlement_levels(), plus vegetation
    (mask) and settlement_distance (surface distance to settlement).

    Returns:
        (columns, is_vegetation): the vegetation cells within the largest d
        of settlement or in an island patch of any set.
    """
    vegetation = read("vegetation", row_start, row_stop) == 1
    columns = {"veg_reach": count_met(read("settlement_distance", row_start, row_stop), spec.reach_m)}
    any_island = np.zeros(vegetation.shape, dtype=bool)
    for k in range(1, spec.n_island_sets + 1):
        in_island = vegetation & (read(f"island_{k}", row_start, row_stop) == 0)
        columns[f"in_island_{k}"] = in_island.astype(np.uint8)
        any_island |= in_island
    return columns, vegetation & ((columns["veg_reach"] > 0) | any_island)


def _unreached_island(read, row_start: int, row_stop: int, spec: LevelSpec) -> np.ndarray:
    """Vegetation cells in an island patch of any island set with no
    settlement within the largest reach: the cells that have no nearest
    settlement cell, so no setting of their own (veg_reach 0)."""
    in_island = np.zeros(read("vegetation", row_start, row_stop).shape, dtype=bool)
    for k in range(1, spec.n_island_sets + 1):
        in_island |= read(f"island_{k}", row_start, row_stop) == 0
    vegetation = read("vegetation", row_start, row_stop) == 1
    unreached = count_met(read("settlement_distance", row_start, row_stop), spec.reach_m) == 0
    return vegetation & in_island & unreached


def _patch_ids(read, row_start: int, row_stop: int) -> np.ndarray:
    """Vegetation patch ids as int64, 0 off patches (the id layer may be read
    as float with NaN for its NoData)."""
    ids = read("patch_ids", row_start, row_stop)
    if ids.dtype.kind == "f":
        ids = np.nan_to_num(ids, nan=0)
    return ids.astype(np.int64)


# Rook neighbours as (cell rows/cols, neighbour rows/cols) slice pairs:
# north, south, west, east.
_ROOK = [
    ((slice(1, None), slice(None)), (slice(None, -1), slice(None))),
    ((slice(None, -1), slice(None)), (slice(1, None), slice(None))),
    ((slice(None), slice(1, None)), (slice(None), slice(None, -1))),
    ((slice(None), slice(None, -1)), (slice(None), slice(1, None))),
]


def enclosing_settings(read, grid: Grid, spec: LevelSpec, strip_rows: int, enclosing_ha: float,
                       groups: pd.Series | None = None) -> pd.DataFrame:
    """Setting levels of the settlement that encloses each island patch with
    unreached cells (decided 2026-12-22, wiki RUI definition, Setting axis).

    Only patches with cells beyond the largest reach of any settlement
    (_unreached_island()) are looked up, as only those cells lack a nearest
    settlement. A patch's enclosing settlement is the setting (spec.
    setting_columns() levels) found on the most rook sides between the
    patch and settlement cells of patches of at least enclosing_ha (the
    size that encloses islands). Grouping sides by setting rather than by
    settlement patch pools two settlements with the same setting, which is
    what the setting needs. Ties go to the larger size level.

    A patch with no such side (bounded only by major roads and water, an
    island through its group across roads) takes the setting with the most
    sides over its whole road group, as the island rule judges it with its
    group (decided 2026-12-22). One with no such side in its group either is
    left out.

    Args:
        read: as level_table(), plus key patch_ids (vegetation patch ids).
        groups: road group label by patch id (ukrui.islands.road_groups());
            None for no groups.

    Returns:
        DataFrame indexed by patch id, one uint8 column per setting column.
    """
    names = spec.setting_columns()
    targets = set()
    for s in strips(grid.height, strip_rows, 0):
        cells = _unreached_island(read, s.core_start, s.core_stop, spec)
        if cells.any():
            targets.update(np.unique(_patch_ids(read, s.core_start, s.core_stop)[cells]).tolist())
    targets.discard(0)
    if not targets:
        return pd.DataFrame(columns=names, dtype=np.uint8).rename_axis("patch_id")
    # Look up the targets and the other members of their road groups.
    lookup = set(targets)
    if groups is not None and len(groups):
        target_groups = groups[groups.index.isin(list(targets))].unique()
        lookup.update(groups.index[groups.isin(target_groups)].tolist())
    target_ids = np.array(sorted(lookup), dtype=np.int64)

    counts = []
    # One halo row, so sides across strip edges are seen; each side is
    # counted from its vegetation cell, which lies in exactly one core.
    for s in strips(grid.height, strip_rows, 1):
        ids = _patch_ids(read, s.read_start, s.read_stop)
        in_target = np.isin(ids, target_ids)
        core = np.zeros(ids.shape, dtype=bool)
        core[s.core] = True
        in_target &= core
        if not in_target.any():
            continue
        area = read("settlement_area", s.read_start, s.read_stop)
        with np.errstate(invalid="ignore"):
            enclosing = (read("settlement", s.read_start, s.read_stop) == 1) & (area >= enclosing_ha)
        levels = setting_levels(read, s.read_start, s.read_stop, spec)
        for cell, neighbour in _ROOK:
            side = in_target[cell] & enclosing[neighbour]
            if side.any():
                counts.append(pd.DataFrame({"patch_id": ids[cell][side],
                                            **{n: levels[n][neighbour][side] for n in names}}))
    if not counts:
        return pd.DataFrame(columns=names, dtype=np.uint8).rename_axis("patch_id")
    sides = pd.concat(counts).value_counts().rename("sides").reset_index()

    def most_sides(table, key):
        return (table.sort_values([key, "sides", "size"], ascending=[True, False, False])
                .drop_duplicates(key).set_index(key)[names])

    chosen = most_sides(sides[sides.patch_id.isin(targets)], "patch_id")
    without = [t for t in sorted(targets) if t not in chosen.index]
    if without and groups is not None and len(groups):
        in_group = groups.reindex(without).dropna().astype(np.int64)
        by_group = sides.assign(group=sides.patch_id.map(groups)).dropna(subset=["group"]).astype({"group": np.int64})
        by_group = by_group.groupby(["group", *names], as_index=False)["sides"].sum()
        group_choice = most_sides(by_group, "group")
        found = group_choice.reindex(in_group.to_numpy()).set_index(in_group.index).dropna()
        chosen = pd.concat([chosen, found])
    return chosen.sort_index()[names].astype(np.uint8)


def _set_enclosing(inherited: dict[str, np.ndarray], enclosing: pd.DataFrame, cells: np.ndarray,
                   ids: np.ndarray) -> None:
    """Give the cells (unreached island cells) of patches in enclosing their
    patch's enclosing setting, in place."""
    position = enclosing.index.get_indexer(ids[cells])
    found = position >= 0
    rows, cols = np.nonzero(cells)
    rows, cols, position = rows[found], cols[found], position[found]
    for name in enclosing.columns:
        inherited[name][rows, cols] = enclosing[name].to_numpy()[position]


def _strip_cells(read, grid: Grid, spec: LevelSpec, strip_rows: int, enclosing_ha: float | None,
                 road_groups: pd.Series | None):
    """The level columns of each strip's core rows, for level_table() and
    level_codes() alike (one copy of the level work).

    Yields:
        (strip, settlement columns, is_settlement, vegetation columns,
        is_vegetation), each array over the strip's core rows. Vegetation
        columns are the settlement columns (the nearest settlement cell's
        levels) followed by the vegetation-only columns.
    """
    enclosing = (enclosing_settings(read, grid, spec, strip_rows, enclosing_ha, road_groups)
                 if enclosing_ha is not None else None)
    halo = halo_rows(max(spec.reach_m), grid.cell_size)
    for s in strips(grid.height, strip_rows, halo):
        levels, is_settlement = settlement_levels(read, s.read_start, s.read_stop, spec)
        own, is_vegetation = vegetation_levels(read, s.core_start, s.core_stop, spec)
        # A vegetation cell takes its nearest settlement cell's levels only
        # if settlement is within the largest d (veg_reach > 0).
        nearest = read("nearest", s.core_start, s.core_stop)
        inherited = nearest_levels(levels, nearest, is_vegetation & (own["veg_reach"] > 0), s.read_start,
                                   grid.width)
        if enclosing is not None and len(enclosing):
            _set_enclosing(inherited, enclosing, _unreached_island(read, s.core_start, s.core_stop, spec),
                           _patch_ids(read, s.core_start, s.core_stop))
        yield (s, {name: values[s.core] for name, values in levels.items()}, is_settlement[s.core],
               {**inherited, **own}, is_vegetation)


def level_table(read, grid: Grid, zones: gpd.GeoDataFrame, id_field: str, spec: LevelSpec,
                strip_rows: int, enclosing_ha: float | None = None,
                road_groups: pd.Series | None = None) -> pd.DataFrame:
    """The level table of one composite: area per zone of each combination
    of levels, for settlement cells and vegetation cells (column kind).

    Superseded by level_codes() + zone_level_table() (2026-12-22); kept until
    their tables are checked against this one, then deleted.

    Vegetation cells carry their nearest settlement cell's levels (read key
    nearest: flat index from the nearest_settlement layer, built with the
    largest d as its cap) in the settlement columns, NO_SETTLEMENT if none
    is in reach. Settlement rows have NA in the vegetation-only columns.

    Args:
        read: read(key, row_start, row_stop) -> rows of one input (keys in
            settlement_levels() and vegetation_levels(), and nearest).
        grid: the inputs' grid.
        zones, id_field: zone polygons and their id column.
        spec: thresholds swept.
        strip_rows: rows per strip (memory grows with strip_rows x width).
        enclosing_ha: if given, island cells with no settlement within the
            largest reach take the setting columns of their enclosing
            settlement (enclosing_settings(); read key patch_ids); their
            other settlement columns stay NO_SETTLEMENT. None leaves them
            all NO_SETTLEMENT.
        road_groups: road group label by patch id, for islands with no
            settlement beside them (enclosing_settings()).
    """
    parts = {"settlement": [], "vegetation": []}
    for s, settlement, is_settlement, vegetation, is_vegetation in _strip_cells(
            read, grid, spec, strip_rows, enclosing_ha, road_groups):
        core_grid = strip_grid(grid, s.core_start, s.core_stop - s.core_start)
        parts["settlement"].append(level_combination_areas(settlement, is_settlement, core_grid, zones, id_field))
        parts["vegetation"].append(level_combination_areas(vegetation, is_vegetation, core_grid, zones, id_field))
    columns = [id_field, "kind", *spec.settlement_columns(), *spec.vegetation_columns(), "area_ha"]
    tables = []
    for kind, strip_tables in parts.items():
        if all(t.empty for t in strip_tables):
            continue
        tables.append(sum_strips(strip_tables, id_field).assign(kind=kind))
    table = pd.concat(tables, ignore_index=True).reindex(columns=columns)
    level_columns = [*spec.settlement_columns(), *spec.vegetation_columns()]
    return table.astype({name: "UInt8" for name in level_columns})


# ---- Two steps: per-cell codes once, then any zone set (2026-12-22) --------------


def is_vegetation_column(name: str) -> bool:
    """True for the columns only vegetation cells have (LevelSpec.
    vegetation_columns(): veg_reach and in_island_<k>)."""
    return name == "veg_reach" or name.startswith("in_island_")


class CodeBook:
    """Global codes for combinations of levels, the same across all strips.

    Each kind of cell (settlement, vegetation) has its own combinations,
    but codes are numbered from one counter, so one raster can hold both
    kinds. Code 0 is left for cells that are not summarised.
    """

    def __init__(self):
        self._known: dict[str, pd.DataFrame] = {}  # kind -> level columns + code
        self._next = 1

    def encode(self, kind: str, columns: dict[str, np.ndarray], include: np.ndarray) -> np.ndarray:
        """Codes of the included cells (uint32, 0 elsewhere); combinations
        not seen before, in any strip, get new codes.

        Args:
            kind: settlement or vegetation.
            columns: name -> 2D uint8 levels, always the same names in the
                same order for a kind.
            include: 2D bool, the cells to code.
        """
        codes = np.zeros(include.shape, dtype=np.uint32)
        if not include.any():
            return codes
        names = list(columns)
        cells = pd.DataFrame({name: columns[name][include] for name in names})
        # Number each distinct combination in this strip from 0 (local), then
        # find or assign its global code.
        local = cells.groupby(names, sort=False).ngroup().to_numpy()
        distinct = cells.assign(local=local).drop_duplicates("local").sort_values("local")
        known = self._known.get(kind)
        if known is None:
            known = pd.DataFrame({**{n: pd.Series(dtype=np.uint8) for n in names},
                                  "code": pd.Series(dtype=np.int64)})
        elif list(known.columns[:-1]) != names:
            raise ValueError(f"The {kind} columns changed between strips.")
        found = distinct.merge(known, on=names, how="left")  # keeps distinct's order
        new = found["code"].isna().to_numpy()
        found.loc[new, "code"] = np.arange(self._next, self._next + new.sum())
        self._next += int(new.sum())
        if self._next > np.iinfo(np.uint32).max:
            raise OverflowError("More combinations of levels than a uint32 code can hold.")
        self._known[kind] = pd.concat([known, found.loc[new, [*names, "code"]].astype({"code": np.int64})],
                                      ignore_index=True)
        by_local = found["code"].to_numpy(dtype=np.uint32)  # row i is local combination i
        codes[include] = by_local[local]
        return codes

    def lookup(self, columns: list[str]) -> pd.DataFrame:
        """Every code with its kind and levels: code, kind, then columns in
        the order given (NA where a kind lacks a column), sorted by code."""
        tables = [table.assign(kind=kind) for kind, table in self._known.items()]
        if not tables:
            return pd.DataFrame(columns=["code", "kind", *columns])
        table = pd.concat(tables, ignore_index=True).sort_values("code")
        table = table.reindex(columns=["code", "kind", *columns]).reset_index(drop=True)
        return table.astype({"code": np.uint32, **{name: "UInt8" for name in columns}})


def level_codes(read, grid: Grid, spec: LevelSpec, strip_rows: int, write, enclosing_ha: float | None = None,
                road_groups: pd.Series | None = None) -> pd.DataFrame:
    """Code every cell of one composite by its combination of levels, once.

    The levels are those of level_table() (same arguments, from the same
    code), but instead of summing them into zones strip by strip, each
    strip's codes are passed to write, so any zone set can be summarised
    later from the code raster (zone_level_table()).

    Args:
        read, grid, spec, strip_rows, enclosing_ha, road_groups: as
            level_table().
        write: write(row_start, codes) stores a strip's codes (uint32, 0 for
            cells not summarised) at row row_start of the code raster; called
            once per strip, in row order, so memory stays one strip.

    Returns:
        The lookup (CodeBook.lookup()): code, kind, settlement columns,
        vegetation columns.

    Raises:
        ValueError: if a cell is both a settlement and a vegetation cell
            (one raster cannot hold both; the masks are meant to be disjoint).
    """
    book = CodeBook()
    for s, settlement, is_settlement, vegetation, is_vegetation in _strip_cells(
            read, grid, spec, strip_rows, enclosing_ha, road_groups):
        if (is_settlement & is_vegetation).any():
            raise ValueError("A cell is both settlement and vegetation; the masks must not overlap.")
        codes = book.encode("settlement", settlement, is_settlement)
        codes[is_vegetation] = book.encode("vegetation", vegetation, is_vegetation)[is_vegetation]
        write(s.core_start, codes)
    return book.lookup([*spec.settlement_columns(), *spec.vegetation_columns()])


def zone_level_table(codes, grid: Grid, zones: gpd.GeoDataFrame, id_field: str,
                     lookup: pd.DataFrame) -> pd.DataFrame:
    """The level table of one composite for any zones, from its code raster:
    the same columns, rows and order as level_table().

    Args:
        codes: the code raster (level_codes()), as anything exactextract
            reads (a file path, or a raster source), with NoData 0.
        grid: its grid, to check the zones' CRS and give the cell area.
        zones, id_field: zone polygons and their id column.
        lookup: the code lookup from level_codes().

    Returns:
        DataFrame: id_field, kind, level columns, area_ha (cells weighted by
        the share of each cell inside the zone).
    """
    _check_same_crs_grid(grid, zones)
    extracted = exact_extract(codes, zones, ["count", "unique", "frac"], include_cols=[id_field], output="pandas")
    long = extracted[[id_field, "unique", "frac", "count"]].explode(["unique", "frac"]).dropna(subset=["unique"])
    if long.empty:
        raise ValueError("No zone has any cells to summarise.")
    rows = lookup.set_index("code").loc[long["unique"].astype(np.int64).to_numpy()].reset_index(drop=True)
    rows.insert(0, id_field, long[id_field].to_numpy())
    rows["area_ha"] = (long["frac"].astype(float) * long["count"].astype(float) * grid.cell_area_ha).to_numpy()

    level_columns = [c for c in lookup.columns if c not in ("code", "kind")]
    tables = []
    for kind in ("settlement", "vegetation"):  # level_table()'s order
        part = rows[rows["kind"] == kind]
        if part.empty:
            continue
        # Settlement rows group without the vegetation-only columns (NA),
        # as level_table() sums them.
        keys = [id_field, *[c for c in level_columns if kind == "vegetation" or not is_vegetation_column(c)]]
        tables.append(part.groupby(keys, as_index=False, sort=True)["area_ha"].sum().assign(kind=kind))
    table = pd.concat(tables, ignore_index=True).reindex(columns=[id_field, "kind", *level_columns, "area_ha"])
    return table.astype({name: "UInt8" for name in level_columns})
