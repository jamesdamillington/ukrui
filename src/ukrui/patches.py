"""Patches: settlements and vegetation patches as connected groups of cells,
with their area, vegetation enclosure by settlement, and class-group shares.

Port of R/patches.R. Design and reasons in docs/wiki/RUI definition.md
("Neighbourhood stage"). Patch statistics are counts per patch, computed
with np.bincount over the id array rather than raster-wide focal and zonal
passes.

Labelling uses scipy.ndimage.label, which replaces
landscapemetrics::get_patches(): in the England timing test (2026-12-14)
get_patches() exceeded 64 GB on one vegetation layer. ndimage.label works on
a 1-byte boolean array and writes 4-byte ids, so England (618M cells) needs
about 0.6 GB in and 2.5 GB out.
"""

import numpy as np
import pandas as pd
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from ukrui import MASK_NODATA

# Cells joined in 4 directions (rook: shared sides) or 8 (queen: sides and
# corners). 8 is the default, matching landscapemetrics (decided 2026-12-01).
_STRUCTURES = {
    4: ndimage.generate_binary_structure(2, 1),
    8: ndimage.generate_binary_structure(2, 2),
}


def patch_ids(mask: np.ndarray, directions: int = 8, corner_barrier: np.ndarray | None = None) -> tuple[np.ndarray, int]:
    """Label touching mask cells with value 1 as patches.

    Args:
        mask: 2D uint8 mask (1 = in set, 0 = other valid cell, 255 = NoData).
        directions: 4 or 8 connectivity.
        corner_barrier: optional boolean array of barrier cells, for the corner
            rule (config block_barrier_corners, decided 2026-12-15): with 8
            directions, two cells touching only at a corner are not joined
            when both cells beside them are barrier, as the surface-distance
            path search does not step between them. This is what lets a
            one-cell road line (8-connected) split a vegetation patch. None
            joins every corner, as before.

    Returns:
        (ids, n): int32 array with ids 1..n on patch cells and 0 elsewhere
        (NoData included), and the number of patches. Ids are arbitrary and
        stable only within one call.
    """
    if directions not in _STRUCTURES:
        raise ValueError(f"directions must be 4 or 8, not {directions}")
    if corner_barrier is None or directions == 4:
        return ndimage.label(mask == 1, structure=_STRUCTURES[directions], output=np.int32)
    if corner_barrier.shape != mask.shape:
        raise ValueError("corner_barrier must have the mask's shape.")
    return _label_with_corner_rule(mask == 1, corner_barrier)


def _label_with_corner_rule(cells: np.ndarray, barrier: np.ndarray) -> tuple[np.ndarray, int]:
    """8-connected labels of cells where corner-only links between cells are
    cut if both cells beside the link are barrier: 4-connected labels, then
    the allowed corner links merge them (connected components of the graph
    of 4-connected patches)."""
    labels, n4 = ndimage.label(cells, structure=_STRUCTURES[4], output=np.int32)
    if n4 == 0:
        return labels, 0
    # Every 2 x 2 block has two corner links; the side cells of each are the
    # other two cells of the block.
    top_left, top_right = labels[:-1, :-1], labels[:-1, 1:]
    bottom_left, bottom_right = labels[1:, :-1], labels[1:, 1:]
    links = (
        (top_left, bottom_right, ~(barrier[:-1, 1:] & barrier[1:, :-1])),
        (top_right, bottom_left, ~(barrier[:-1, :-1] & barrier[1:, 1:])),
    )
    pairs = []
    for a, b, open_corner in links:
        link = open_corner & (a > 0) & (b > 0) & (a != b)
        pairs.append(np.stack([a[link], b[link]], axis=1))
    pairs = np.unique(np.concatenate(pairs), axis=0)
    graph = coo_matrix((np.ones(len(pairs), np.int8), (pairs[:, 0], pairs[:, 1])), shape=(n4 + 1, n4 + 1))
    n, component = connected_components(graph, directed=False)
    # Component of label 0 (not a patch) is its own; renumber patches 1..n in
    # order of their first 4-connected label, i.e. raster order.
    _, first = np.unique(component[1:], return_index=True)
    order = np.empty(n, np.int32)
    order[component[1:][np.sort(first)]] = np.arange(1, len(first) + 1, dtype=np.int32)
    lookup = np.concatenate([[0], order[component[1:]]]).astype(np.int32)
    return lookup[labels], len(first)


def patch_area_by_id(ids: np.ndarray, n: int, cell_area_ha: float) -> np.ndarray:
    """Area of every patch in hectares, indexed by patch id.

    Uses the nominal cell area (e.g. 0.0625 ha for 25 m cells), as the R
    version does (terra::cellSize(transform = FALSE)), so thresholds do not
    depend on position.

    Returns:
        float64 array of length n + 1; element i is the area of patch i and
        element 0 (not a patch) is NaN.
    """
    area = np.bincount(ids.ravel(), minlength=n + 1) * cell_area_ha
    area[0] = np.nan
    return area


def patch_area(ids: np.ndarray, n: int, cell_area_ha: float) -> np.ndarray:
    """Area of each cell's patch in hectares: float32 on patch cells, NaN elsewhere."""
    # Index a float32 copy of the per-patch table, so the per-cell result is
    # 4 bytes per cell rather than 8.
    return patch_area_by_id(ids, n, cell_area_ha).astype(np.float32)[ids]


# ---- Settlements -------------------------------------------------------------


def threshold_settlement(
    built_mask: np.ndarray, ids: np.ndarray, area_by_id: np.ndarray, min_settlement_ha: float
) -> np.ndarray:
    """Settlement mask from built patches already labelled, for one minimum size.

    Lets several minimum sizes share one labelling (see settlement_masks()).
    The threshold is inclusive; a minimum of 0 returns the built mask.

    Returns:
        uint8 mask: 1 for cells of built patches of at least
        min_settlement_ha, 0 for other valid cells (including smaller built
        patches), 255 for NoData.
    """
    # Comparisons with NaN (id 0, not a patch) are False, so id 0 is never kept.
    with np.errstate(invalid="ignore"):
        keep = area_by_id >= min_settlement_ha
    settlement = keep[ids].astype(np.uint8)
    settlement[built_mask == MASK_NODATA] = MASK_NODATA
    return settlement


def water_bridges(built_mask: np.ndarray, water: np.ndarray, radius_cells: int) -> np.ndarray:
    """Water cells that join built patches across narrow water.

    A morphological closing of built land with a disk of radius_cells fills
    gaps up to about 2 * radius_cells cells wide; the filled cells that are
    water become bridges (config water_bridge_m, decided 2026-12-21: a
    100 m default, radius 2 for 25 m cells, so York is one settlement
    across the Ouse). Gaps across land are never bridged, so villages near
    a town stay separate. Cells beyond the raster edge count as not built
    (border_value 0), so the edge creates no bridges.

    Args:
        built_mask: uint8 mask (1 = built, 0 = other valid cell, 255 = NoData).
        water: boolean array of water cells (LCM 13, 14), same shape.
        radius_cells: disk radius in cells; 0 gives no bridges.

    Returns:
        Boolean array, True on bridge cells.
    """
    if water.shape != built_mask.shape:
        raise ValueError("water must have the built mask's shape.")
    if radius_cells < 0:
        raise ValueError("radius_cells must be 0 or more.")
    built = built_mask == 1
    if radius_cells == 0:
        return np.zeros_like(built)
    y, x = np.ogrid[-radius_cells: radius_cells + 1, -radius_cells: radius_cells + 1]
    disk = x * x + y * y <= radius_cells * radius_cells
    closed = ndimage.binary_closing(built, structure=disk, border_value=0)
    return closed & water & ~built


def settlement_patch_ids(
    built_mask: np.ndarray, bridge: np.ndarray | None = None, directions: int = 8
) -> tuple[np.ndarray, int]:
    """Label built patches, joined across bridge cells (see water_bridges()).

    Bridge cells link patches but are not part of any settlement: their id
    is set to 0 afterwards, so patch areas count built cells only. A label
    made of bridge cells alone has area 0, below any minimum size.

    Returns:
        (ids, n) as patch_ids(), with ids only on built cells.
    """
    if bridge is None:
        return patch_ids(built_mask, directions)
    if bridge.shape != built_mask.shape:
        raise ValueError("bridge must have the built mask's shape.")
    joined = np.where(bridge, np.uint8(1), built_mask)
    ids, n = patch_ids(joined, directions)
    ids[built_mask != 1] = 0
    return ids, n


def settlement_mask(
    built_mask: np.ndarray, min_settlement_ha: float, cell_area_ha: float, directions: int = 8,
    bridge: np.ndarray | None = None,
) -> np.ndarray:
    """Mask of built cells in settlements of at least min_settlement_ha.

    Built land is not size-filtered in the masks; minimum settlement size is
    a sweep parameter (1, 5, 25 ha; decided 2026-12-01 and 2026-12-08).
    bridge: optional water bridge cells (water_bridges()); None joins
    nothing across water.
    """
    ids, n = settlement_patch_ids(built_mask, bridge, directions)
    return threshold_settlement(built_mask, ids, patch_area_by_id(ids, n, cell_area_ha), min_settlement_ha)


def settlement_masks(
    built_mask: np.ndarray, min_settlement_ha: list[float], cell_area_ha: float, directions: int = 8,
    bridge: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """One settlement mask per minimum size, keyed e.g. "settlement_5ha".

    Built patches are labelled once (joined across bridge cells, if given)
    and shared by every size.
    """
    ids, n = settlement_patch_ids(built_mask, bridge, directions)
    area_by_id = patch_area_by_id(ids, n, cell_area_ha)
    return {
        settlement_layer_name(min_ha): threshold_settlement(built_mask, ids, area_by_id, min_ha)
        for min_ha in min_settlement_ha
    }


def settlement_layer_name(min_settlement_ha: float) -> str:
    """Layer name for one minimum settlement size, as in R: "settlement_5ha"."""
    return f"settlement_{min_settlement_ha:g}ha"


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


# ---- Class-group shares ------------------------------------------------------


def patch_class_shares(
    ids: np.ndarray, n: int, class_raster: np.ndarray, class_groups: dict[str, list[int]]
) -> pd.DataFrame:
    """Share of each patch's cells in each class group (the patch labels).

    Groups that do not occur in a patch get share 0, so a
    veg_no_arable patch has 0 for arable.

    Args:
        ids: int32 patch ids, 0 off patches.
        n: number of patches.
        class_raster: LCM class codes on the same grid.
        class_groups: group name -> class codes, e.g. the 8 vegetation class
            groups (decided 2026-12-07).

    Returns:
        DataFrame with one row per patch: patch_id (1..n), then one column
        per class group, in the order given.
    """
    if ids.shape != class_raster.shape:
        raise ValueError("ids and class_raster must share the same grid.")
    cells = np.bincount(ids.ravel(), minlength=n + 1)[1:]
    shares = {"patch_id": np.arange(1, n + 1, dtype=np.int32)}
    for group, codes in class_groups.items():
        in_group = np.isin(class_raster, codes)
        shares[group] = np.bincount(ids[in_group], minlength=n + 1)[1:] / cells
    return pd.DataFrame(shares)
