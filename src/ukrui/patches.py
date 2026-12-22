"""Patches: connected groups of cells in a mask, with their area and
class-group shares. Settlements (built patches by size, joined across narrow
water) are in ukrui.settlements; vegetation enclosure by settlement, for
interface islands, is in ukrui.islands.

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
