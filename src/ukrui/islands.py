"""Interface island rule, applied to the island tables of the enclosure step.

The enclosure step (ukrui.pipeline.enclosure_step) writes, per vegetation
patch, its perimeter sides by what lies beyond them
(vegetation_patch_sides.csv) and, for sides that look across a major road
onto another vegetation patch, which patch they see
(vegetation_patch_road_pairs.csv). This module turns those counts into
islands for one parameter set (wiki RUI definition, enclosure and island
floor).

Groups across roads (tried 2026-12-18): patches linked by sides that face
each other across a major road, directly or through a chain of such links,
form a group. A patch is an island if it passes the island test on its own
(its road_vegetation sides counted as open land) or if its group does; the
group is tested as one patch, with the road sides between its members left
out and its area the sum of theirs. So a park cut in two by a road
(Osterley, Crossness) is judged whole, while a strip between a town and a
bypass with countryside across the road joins the countryside's group,
which is too big and not enclosed. Earlier two-pass rules (a side counts as
enclosing if the patch across the road is an island on its own) could not
tell these apart: two strips facing each other look the same as a park cut
in two.
"""

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from ukrui import MASK_NODATA


def _passes(enclosing, open_sides, barrier, area_ha, enclosure_min, floor_min, max_ha) -> pd.Series:
    """Island test: enclosure = enclosing / (enclosing + open sides) at least
    enclosure_min, floor = enclosing / all sides at least floor_min, area at
    most max_ha. Units with no counted side (only barrier/NoData) fail."""
    counted = enclosing + open_sides
    enclosure = enclosing / counted.where(counted > 0)
    floor = enclosing / (counted + barrier).where(counted + barrier > 0)
    return (enclosure >= enclosure_min) & (floor >= floor_min) & (area_ha <= max_ha)


def _group_labels(pairs: pd.DataFrame, max_id: int) -> np.ndarray:
    """Group label of every patch id from 0 to the largest id in pairs or
    max_id: connected components of the road pair graph (a patch in no pair
    is a group of its own)."""
    n = int(max(max_id, pairs.patch_id.max(), pairs.across_patch_id.max())) + 1
    graph = coo_matrix((np.ones(len(pairs)), (pairs.patch_id, pairs.across_patch_id)), shape=(n, n))
    return connected_components(graph, directed=False)[1]


def road_groups(road_pairs: pd.DataFrame | None, composite: str, settlement_ha: float) -> pd.Series:
    """Group label of each patch that faces another across a major road
    (the groups of island_patch_ids()), indexed by patch id. Patches in no
    pair are left out: each is a group of its own."""
    if road_pairs is None:
        return pd.Series(dtype=np.int64)
    pairs = road_pairs[(road_pairs.composite == composite) & (road_pairs.min_settlement_ha == settlement_ha)]
    if pairs.empty:
        return pd.Series(dtype=np.int64)
    ids = np.unique(np.concatenate([pairs.patch_id.to_numpy(), pairs.across_patch_id.to_numpy()]))
    return pd.Series(_group_labels(pairs, int(ids.max()))[ids], index=pd.Index(ids, name="patch_id"))


def island_patch_ids(
    sides: pd.DataFrame, road_pairs: pd.DataFrame | None, composite: str, settlement_ha: float,
    enclosure_min: float, floor_min: float, max_ha: float,
) -> np.ndarray:
    """Ids of the vegetation patches of one composite that are interface islands.

    The island test: enclosure (settlement sides / settlement, small built,
    other land and open road sides; water, NoData and raster-edge sides left
    out) at least enclosure_min, floor (settlement sides / all sides) at
    least floor_min, and area at most max_ha. Built land under the enclosing
    settlement size counts as open land. A patch is an island if it passes
    on its own or if its group of patches joined across roads passes.

    Args:
        sides: island table (composite, min_settlement_ha, patch_id,
            area_ha, settlement_sides, minor_built_sides, other_sides,
            road_vegetation_sides, barrier_sides). Tables without
            minor_built_sides or road_vegetation_sides (older runs) count
            them as 0.
        road_pairs: road pair table (composite, min_settlement_ha,
            patch_id, across_patch_id, sides), or None for no groups.
        composite: vegetation composite.
        settlement_ha: enclosing settlement size (island_min_settlement_ha).
        enclosure_min, floor_min, max_ha: the island parameters.

    Returns:
        Sorted int64 array of island patch ids.
    """
    table = sides[(sides.composite == composite) & (sides.min_settlement_ha == settlement_ha)].set_index("patch_id")
    zero = pd.Series(0, index=table.index)
    table = table.assign(minor_built_sides=table.get("minor_built_sides", zero),
                         road_vegetation_sides=table.get("road_vegetation_sides", zero))
    params = dict(enclosure_min=enclosure_min, floor_min=floor_min, max_ha=max_ha)

    # On its own: road sides onto other vegetation count as open land.
    own_open = table.minor_built_sides + table.other_sides + table.road_vegetation_sides
    on_own = _passes(table.settlement_sides, own_open, table.barrier_sides, table.area_ha, **params)
    pairs = None if road_pairs is None else road_pairs[
        (road_pairs.composite == composite) & (road_pairs.min_settlement_ha == settlement_ha)]
    if pairs is None or pairs.empty:
        return np.sort(table.index[on_own].to_numpy())

    # Groups: connected components of the graph of road pairs. Every
    # road_vegetation side faces another patch, so within a group they are
    # all internal and drop out of the group's sides.
    labels = _group_labels(pairs, int(table.index.max()))
    group = pd.Series(labels[table.index], index=table.index)
    totals = table.groupby(group)[["area_ha", "settlement_sides", "minor_built_sides", "other_sides",
                                   "barrier_sides"]].sum()
    group_passes = _passes(totals.settlement_sides, totals.minor_built_sides + totals.other_sides,
                           totals.barrier_sides, totals.area_ha, **params)
    in_island_group = group.map(group_passes).fillna(False).astype(bool)
    return np.sort(table.index[on_own | in_island_group].to_numpy())


def island_set_name(enclosure_min: float, floor_min: float, max_ha: float) -> str:
    """Name of one island parameter set in layer and column names, e.g.
    "enc0.75_floor0_max2000ha"."""
    return f"enc{enclosure_min:g}_floor{floor_min:g}_max{max_ha:g}ha"


# ---- Vegetation enclosure ----------------------------------------------------

# Rook neighbours as (vegetation cell slice, neighbour slice) pairs over rows
# and columns: north, south, west and east. Cells beyond the raster edge have
# no pair, so they are left out like NoData.
_ROOK_PAIRS = [
    ((slice(1, None), slice(None)), (slice(None, -1), slice(None))),
    ((slice(None, -1), slice(None)), (slice(1, None), slice(None))),
    ((slice(None), slice(1, None)), (slice(None), slice(None, -1))),
    ((slice(None), slice(None, -1)), (slice(None), slice(1, None))),
]


# Rook steps (row, column), in the order of _ROOK_PAIRS: the neighbour of a
# cell is one step away in this direction.
_ROOK_STEPS = [(-1, 0), (1, 0), (0, -1), (0, 1)]


def enclosure_by_id(
    vegetation_ids: np.ndarray, n: int, settlement: np.ndarray, barrier_mask: np.ndarray,
    built_mask: np.ndarray | None = None, road_mask: np.ndarray | None = None,
    road_across_cells: int = 4,
) -> np.ndarray:
    """Enclosure of each vegetation patch by settlement, indexed by patch id.

    Enclosure is the share of a patch's perimeter, counted in cell sides,
    that borders a settlement cell. Perimeter sides are the four sides of
    each vegetation cell (rook neighbours), so diagonal contact does not
    count even though patches are 8-connected. A rook neighbour of a
    vegetation cell is either vegetation of the same patch (not perimeter)
    or another cell:
        - settlement cell: numerator and denominator;
        - other valid, non-barrier cell: denominator only (e.g. arable next
          to a veg_seminatural patch);
        - built land that is not settlement and not road (built patches
          below the minimum settlement size): denominator only, like other
          land (leaving it out was tried and reverted on 2026-12-18);
        - major road (with road_mask: barrier road lines and major-road
          cells relabelled from built land): the side counts as what lies
          straight across the road (decided 2026-12-18), found by stepping
          on in the same direction through road cells, up to
          road_across_cells cells: settlement counts as settlement (a park
          beside a city dual carriageway is still enclosed); the same patch
          means the road runs through the patch, so the side is not
          perimeter; water, NoData or the raster edge is barrier; another
          vegetation patch is road_vegetation, open land here and in the
          enclosure raster, but enclosing in the island rule if that patch
          is itself an island (two passes, analysis/map_rui_types.py;
          decided 2026-12-18); anything else (arable, other land), or still
          road after road_across_cells, is other land (a strip between a
          town and its bypass is not enclosed). Without road_mask, road
          cells count by their own class (barrier lines as barrier,
          relabelled road cells as other land);
        - barrier (water, rock, sediment) or NoData: left out of both
          (decided 2026-12-07), so vegetation between housing and a river
          reads as enclosed;
        - beyond the raster edge: treated as NoData, left out.

    ASSUMPTION: settlement and barrier cells are never vegetation (decided
    2026-12-08). This holds for the current LCM groupings, but would fail if
    built land were split so some of it also counts as vegetation (e.g.
    gardens as fuel, UrbanFLARE). Raises ValueError if the layers overlap.

    Args:
        vegetation_ids: int32 patch ids of one vegetation composite
            (patch_ids()), 0 off patches.
        n: number of vegetation patches.
        settlement: uint8 settlement mask for one minimum size; its 255 cells
            define NoData.
        barrier_mask: uint8 barrier mask (water, rock, sediment, and barrier
            road lines when roads are on).
        built_mask: optional uint8 mask of all built land (masks_base
            built, LCM Urban and Suburban, before roads are relabelled).
        road_mask: optional uint8 mask, 1 on major-road cells (roads
            barrier_line and road).
        road_across_cells: most road cells crossed when looking across a
            road (4 = 100 m at 25 m, a dual carriageway at an angle).

    Returns:
        float64 array of length n + 1: enclosure (0-1) of patch i, NaN for
        id 0 and for patches with no counted side (bordered only by barrier
        and NoData).
    """
    sides = perimeter_sides_by_id(vegetation_ids, n, settlement, barrier_mask, built_mask, road_mask, road_across_cells)
    return enclosure_from_sides(sides)


def enclosure_from_sides(sides: dict[str, np.ndarray]) -> np.ndarray:
    """Enclosure by patch id from perimeter_sides_by_id() counts:
    settlement / (settlement + minor_built + other + road_vegetation), NaN
    for id 0 and for patches with no counted side. Vegetation across a road
    counts as open land here; the island rule may count it as enclosing."""
    open_sides = sides["minor_built"] + sides["other"] + sides.get("road_vegetation", 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        enclosure = sides["settlement"] / (sides["settlement"] + open_sides)
    enclosure[0] = np.nan
    return enclosure


def perimeter_sides_by_id(
    vegetation_ids: np.ndarray, n: int, settlement: np.ndarray, barrier_mask: np.ndarray,
    built_mask: np.ndarray | None = None, road_mask: np.ndarray | None = None,
    road_across_cells: int = 4, return_road_pairs: bool = False,
) -> dict[str, np.ndarray] | tuple[dict[str, np.ndarray], pd.DataFrame]:
    """Perimeter sides of each vegetation patch by what lies beyond them,
    indexed by patch id, for the island rules (applied in R and in
    analysis/map_rui_types.py from these counts):
        - settlement: a settlement cell, or one straight across a road;
        - minor_built: built land that is neither settlement nor road
          (with built_mask: built patches below the minimum settlement
          size); always 0 without built_mask;
        - other: any other valid, non-barrier cell outside the patch, or
          one straight across a road that is not vegetation (see
          enclosure_by_id());
        - road_vegetation: a cell of another vegetation patch straight
          across a road;
        - barrier: a barrier cell (rivers, rock), a NoData cell or the
          raster edge, directly or straight across a road.
    Sides on a road that runs through the patch itself are not counted.
    Enclosure is settlement / (settlement + minor_built + other)
    (enclosure_by_id()). The minimum settlement share of the whole
    perimeter for islands (decided 2026-12-15) is settlement / all sides,
    so a field boxed in by motorways and a little housing, or among
    scattered hamlets, is not an island.

    Same inputs and assumptions as enclosure_by_id(); raises ValueError if
    the grids differ or vegetation overlaps settlement or barrier.

    Returns:
        {"settlement", "minor_built", "other", "road_vegetation", "barrier"}:
        int64 arrays of length n + 1; element 0 (not a patch) is
        meaningless. With return_road_pairs, also a table of the
        road_vegetation sides by the patch seen across the road
        (patch_id, across_patch_id, sides), for the island rule's second
        pass.
    """
    if not (vegetation_ids.shape == settlement.shape == barrier_mask.shape):
        raise ValueError("vegetation_ids, settlement and barrier_mask must share the same grid.")
    for name, extra in (("built_mask", built_mask), ("road_mask", road_mask)):
        if extra is not None and extra.shape != settlement.shape:
            raise ValueError(f"{name} must share the grid of the other layers.")
    is_vegetation = vegetation_ids > 0
    if np.any(is_vegetation & ((settlement == 1) | (barrier_mask == 1))):
        raise ValueError(
            "Some vegetation cells are also settlement or barrier cells; "
            "enclosure assumes these sets are disjoint."
        )

    is_settlement = settlement == 1
    # Road cells (never vegetation or settlement; NoData wins): counted by
    # what lies across them, below, not by their own class.
    if road_mask is None:
        is_road = np.zeros_like(is_settlement)
    else:
        is_road = (road_mask == 1) & (settlement != MASK_NODATA) & ~is_vegetation & ~is_settlement
    # Valid, not barrier, not vegetation, not settlement.
    is_valid_open = (settlement != MASK_NODATA) & (barrier_mask != 1) & ~is_vegetation & ~is_settlement
    if built_mask is None:
        is_minor_built = np.zeros_like(is_settlement)
    else:
        is_minor_built = is_valid_open & (built_mask == 1) & ~is_road
    is_other = is_valid_open & ~is_minor_built & ~is_road
    # A vegetation cell's rook neighbour that is vegetation is in the same
    # patch, so every other neighbour is a perimeter side.
    is_barrier = ~is_vegetation & ~is_settlement & ~is_valid_open & ~is_road

    names = ("settlement", "minor_built", "other", "barrier")
    beyond_masks = (is_settlement, is_minor_built, is_other, is_barrier)
    counts = {name: np.zeros(n + 1, dtype=np.int64) for name in (*names, "road_vegetation")}
    for cell, neighbour in _ROOK_PAIRS:
        ids = vegetation_ids[cell]
        for name, beyond in zip(names, beyond_masks):
            counts[name] += np.bincount(ids[beyond[neighbour]], minlength=n + 1)
    # Sides on the raster edge, beyond the buffered clip: like NoData.
    for edge in (vegetation_ids[0, :], vegetation_ids[-1, :], vegetation_ids[:, 0], vegetation_ids[:, -1]):
        counts["barrier"] += np.bincount(edge, minlength=n + 1)
    pairs = pd.DataFrame({"patch_id": [], "across_patch_id": [], "sides": []}, dtype=np.int64)
    if is_road.any():
        pairs = _add_road_sides(counts, vegetation_ids, is_road, is_settlement, is_barrier, road_across_cells)
    return (counts, pairs) if return_road_pairs else counts


def _add_road_sides(
    counts: dict[str, np.ndarray], vegetation_ids: np.ndarray, is_road: np.ndarray,
    is_settlement: np.ndarray, is_barrier: np.ndarray, road_across_cells: int,
) -> pd.DataFrame:
    """Add each vegetation side that faces a road cell to counts, by the
    first non-road cell straight across the road (enclosure_by_id()), and
    return the road_vegetation sides by patch pair."""
    n_rows, n_cols = vegetation_ids.shape
    padded_road = np.pad(is_road, 1)
    n = len(counts["settlement"]) - 1
    pair_parts = []
    for d_row, d_col in _ROOK_STEPS:
        # Vegetation cells whose neighbour in this direction is road: few,
        # so the walk across works on their indices only.
        faces_road = (vegetation_ids > 0) & padded_road[1 + d_row:1 + d_row + n_rows, 1 + d_col:1 + d_col + n_cols]
        rows, cols = np.nonzero(faces_road)
        patch = vegetation_ids[rows, cols]
        side = np.full(len(rows), "other", dtype=object)
        across = np.zeros(len(rows), dtype=np.int64)  # patch seen across the road
        open_ = np.ones(len(rows), dtype=bool)  # still on road, unresolved
        for step in range(2, road_across_cells + 2):
            r, c = rows + step * d_row, cols + step * d_col
            inside = (r >= 0) & (r < n_rows) & (c >= 0) & (c < n_cols)
            # Off the raster edge: like NoData.
            side[open_ & ~inside] = "barrier"
            open_ &= inside
            at = np.flatnonzero(open_)
            rr, cc = r[at], c[at]
            still_road = is_road[rr, cc]
            beyond_ids = vegetation_ids[rr, cc]
            done = at[~still_road]
            kind = np.full(len(at), "other", dtype=object)
            kind[is_barrier[rr, cc]] = "barrier"
            kind[is_settlement[rr, cc]] = "settlement"
            # Another vegetation patch across the road (judged by the island
            # rule); the road runs through this patch: not a perimeter side.
            kind[beyond_ids > 0] = "road_vegetation"
            kind[beyond_ids == patch[at]] = "inside"
            side[done] = kind[~still_road]
            across[done] = beyond_ids[~still_road]
            open_[done] = False
        for name in ("settlement", "other", "barrier", "road_vegetation"):
            counts[name] += np.bincount(patch[side == name], minlength=n + 1)
        seen = side == "road_vegetation"
        pair_parts.append(pd.DataFrame({"patch_id": patch[seen], "across_patch_id": across[seen]}))
    pairs = pd.concat(pair_parts, ignore_index=True)
    return (pairs.groupby(["patch_id", "across_patch_id"]).size().rename("sides").reset_index()
            .astype(np.int64))


def vegetation_enclosure(
    vegetation_ids: np.ndarray, n: int, settlement: np.ndarray, barrier_mask: np.ndarray,
    built_mask: np.ndarray | None = None, road_mask: np.ndarray | None = None,
    road_across_cells: int = 4,
) -> np.ndarray:
    """Enclosure of each cell's patch: float32 on patch cells, NaN elsewhere.

    See enclosure_by_id() for the rules.
    """
    by_id = enclosure_by_id(vegetation_ids, n, settlement, barrier_mask, built_mask, road_mask, road_across_cells)
    return by_id.astype(np.float32)[vegetation_ids]
