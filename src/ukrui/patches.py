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


def settlement_mask(
    built_mask: np.ndarray, min_settlement_ha: float, cell_area_ha: float, directions: int = 8
) -> np.ndarray:
    """Mask of built cells in settlements of at least min_settlement_ha.

    Built land is not size-filtered in the masks; minimum settlement size is
    a sweep parameter (1, 5, 25 ha; decided 2026-12-01 and 2026-12-08).
    """
    ids, n = patch_ids(built_mask, directions)
    return threshold_settlement(built_mask, ids, patch_area_by_id(ids, n, cell_area_ha), min_settlement_ha)


def settlement_masks(
    built_mask: np.ndarray, min_settlement_ha: list[float], cell_area_ha: float, directions: int = 8
) -> dict[str, np.ndarray]:
    """One settlement mask per minimum size, keyed e.g. "settlement_5ha".

    Built patches are labelled once and shared by every size.
    """
    ids, n = patch_ids(built_mask, directions)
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


def enclosure_by_id(
    vegetation_ids: np.ndarray, n: int, settlement: np.ndarray, barrier_mask: np.ndarray,
    built_mask: np.ndarray | None = None, road_line_mask: np.ndarray | None = None,
    road_lines_open: bool = True,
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
        - built land that is not settlement (built patches below the
          minimum settlement size, and major-road cells relabelled from
          built land): denominator only, like other land. Leaving it out
          (tried on 2026-12-18) rescued a few parks beside roads but made
          strips between towns and their bypasses islands, adding about a
          third to island area on London SE; reverted the same day. It is
          counted separately (minor_built) so the choice can be revisited;
        - barrier road line (with road_line_mask): denominator only by
          default (road_lines_open, decided 2026-12-18), as a bypass runs
          through countryside; left out like other barriers with
          road_lines_open=False. A switch to sweep: open removes strips
          between towns and bypasses (south St Albans) but also commons
          along urban dual carriageways (Wimbledon and Putney Commons);
        - other barrier (water, rock, sediment) or NoData: left out of both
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
        road_line_mask: optional uint8 mask of barrier road lines (roads
            barrier_line); its cells are counted as road_line, not barrier.
        road_lines_open: count road_line sides as open land (default) or
            leave them out like other barriers.

    Returns:
        float64 array of length n + 1: enclosure (0-1) of patch i, NaN for
        id 0 and for patches with no counted side (bordered only by barrier
        and NoData).
    """
    sides = perimeter_sides_by_id(vegetation_ids, n, settlement, barrier_mask, built_mask, road_line_mask)
    return enclosure_from_sides(sides, road_lines_open)


def enclosure_from_sides(sides: dict[str, np.ndarray], road_lines_open: bool = True) -> np.ndarray:
    """Enclosure by patch id from perimeter_sides_by_id() counts:
    settlement / (settlement + minor_built + other [+ road_line]), with
    road_line included when road_lines_open; NaN for id 0 and for patches
    with no counted side."""
    open_sides = sides["minor_built"] + sides["other"] + (sides["road_line"] if road_lines_open else 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        enclosure = sides["settlement"] / (sides["settlement"] + open_sides)
    enclosure[0] = np.nan
    return enclosure


def perimeter_sides_by_id(
    vegetation_ids: np.ndarray, n: int, settlement: np.ndarray, barrier_mask: np.ndarray,
    built_mask: np.ndarray | None = None, road_line_mask: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """Perimeter sides of each vegetation patch by what lies beyond them,
    indexed by patch id, for the island rules (applied in R and in
    analysis/map_rui_types.py from these counts):
        - settlement: a settlement cell;
        - minor_built: built land that is not settlement (with built_mask:
          built patches below the minimum settlement size, and major-road
          cells relabelled from built land); always 0 without built_mask;
        - road_line: a barrier road line cell (with road_line_mask); always
          0 without it, when such cells count as barrier;
        - other: any other valid, non-barrier cell outside the patch;
        - barrier: any other barrier cell (rivers, rock, sediment), a NoData
          cell or the raster edge.
    Enclosure is settlement / (settlement + minor_built + other), plus
    road_line by default (enclosure_by_id()). The minimum settlement share
    of the whole perimeter for islands (decided 2026-12-15) is settlement /
    all sides, so a field boxed in by motorways and a little housing, or
    among scattered hamlets, is not an island.

    Same inputs and assumptions as enclosure_by_id(); raises ValueError if
    the grids differ or vegetation overlaps settlement or barrier.

    Returns:
        {"settlement", "minor_built", "road_line", "other", "barrier"}: int64
        arrays of length n + 1; element 0 (not a patch) is meaningless.
    """
    if not (vegetation_ids.shape == settlement.shape == barrier_mask.shape):
        raise ValueError("vegetation_ids, settlement and barrier_mask must share the same grid.")
    for name, extra in (("built_mask", built_mask), ("road_line_mask", road_line_mask)):
        if extra is not None and extra.shape != settlement.shape:
            raise ValueError(f"{name} must share the grid of the other layers.")
    is_vegetation = vegetation_ids > 0
    if np.any(is_vegetation & ((settlement == 1) | (barrier_mask == 1))):
        raise ValueError(
            "Some vegetation cells are also settlement or barrier cells; "
            "enclosure assumes these sets are disjoint."
        )

    is_settlement = settlement == 1
    # Valid, not barrier, not vegetation, not settlement.
    is_valid_open = (settlement != MASK_NODATA) & (barrier_mask != 1) & ~is_vegetation & ~is_settlement
    if built_mask is None:
        is_minor_built = np.zeros_like(is_settlement)
    else:
        is_minor_built = is_valid_open & (built_mask == 1)
    is_other = is_valid_open & ~is_minor_built
    if road_line_mask is None:
        is_road_line = np.zeros_like(is_settlement)
    else:
        # Road line cells are removed from vegetation and (after the size
        # filter) from settlement, so they are never either; NoData wins.
        is_road_line = (road_line_mask == 1) & (settlement != MASK_NODATA) & ~is_vegetation & ~is_settlement
    # A vegetation cell's rook neighbour that is vegetation is in the same
    # patch, so every other neighbour is a perimeter side.
    is_barrier = ~is_vegetation & ~is_settlement & ~is_valid_open & ~is_road_line

    names = ("settlement", "minor_built", "road_line", "other", "barrier")
    beyond_masks = (is_settlement, is_minor_built, is_road_line, is_other, is_barrier)
    counts = {name: np.zeros(n + 1, dtype=np.int64) for name in names}
    for cell, neighbour in _ROOK_PAIRS:
        ids = vegetation_ids[cell]
        for name, beyond in zip(names, beyond_masks):
            counts[name] += np.bincount(ids[beyond[neighbour]], minlength=n + 1)
    # Sides on the raster edge, beyond the buffered clip: like NoData.
    for edge in (vegetation_ids[0, :], vegetation_ids[-1, :], vegetation_ids[:, 0], vegetation_ids[:, -1]):
        counts["barrier"] += np.bincount(edge, minlength=n + 1)
    return counts


def vegetation_enclosure(
    vegetation_ids: np.ndarray, n: int, settlement: np.ndarray, barrier_mask: np.ndarray,
    built_mask: np.ndarray | None = None, road_line_mask: np.ndarray | None = None,
    road_lines_open: bool = True,
) -> np.ndarray:
    """Enclosure of each cell's patch: float32 on patch cells, NaN elsewhere.

    See enclosure_by_id() for the rules.
    """
    by_id = enclosure_by_id(vegetation_ids, n, settlement, barrier_mask, built_mask, road_line_mask, road_lines_open)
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
