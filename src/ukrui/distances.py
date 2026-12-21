"""Distance layers: surface-spread distance around barriers, and straight-line
distance, from every valid cell to the nearest target cell.

Port of surface_distance() and straight_distance() in R/neighbourhood.R.
Codes in the outputs (float32), as in R (decided 2026-12-01):
    NaN  NoData, and nothing else;
    Inf  a valid cell no target reaches: barrier cells themselves, cells cut
         off by barriers, and (surface distance only) cells beyond the cap.
NoData stays NaN even when it acts as a barrier to surface spread
(nodata_barrier), so the two can still be told apart.
Inf keeps a rule such as "distance <= d" False rather than undefined, so
combined reach rules stay True/False on every valid cell.

Surface distance is capped (decided 2026-12-14, config
max_surface_distance_m): R's terra::gridDist computed every distance and
took 4.4 h on England, while every swept rule only asks "within d?".
"""

import heapq

import numba
import numpy as np
from scipy import ndimage

from ukrui import MASK_NODATA


@numba.njit(cache=True)
def _borders_open_cell(is_target, is_barrier, row, col):
    """True if any of the cell's 8 neighbours is neither target nor barrier."""
    height, width = is_target.shape
    for d_row in range(-1, 2):
        for d_col in range(-1, 2):
            r, c = row + d_row, col + d_col
            if 0 <= r < height and 0 <= c < width and not is_target[r, c] and not is_barrier[r, c]:
                return True
    return False


@numba.njit(cache=True)
def _capped_path_distance(is_target, is_barrier, cell_size, max_distance, block_corners, track_source=False):
    """Shortest 8-direction path length from each cell to the nearest target,
    up to max_distance (multi-source Dijkstra).

    Steps cost cell_size along rows and columns and cell_size * sqrt(2)
    diagonally, as in terra::gridDist, so on open ground distances
    overestimate straight-line distance by up to about 8% (accepted,
    2026-12-01). Paths never enter barrier cells. With block_corners, a
    diagonal step is also refused when both cells beside it (sharing its
    row or its column) are barrier, so a barrier line one cell wide whose
    cells touch only at corners still seals (decided 2026-12-15, for
    one-cell road barriers). Without it, paths may squeeze between such
    cells, as in gridDist.

    With track_source, also records the flat index of the target cell each
    shortest path starts from (surface_nearest()); otherwise that array is a
    1 x 1 placeholder, so plain distance runs use no extra memory. Ties go
    to whichever target's path is taken from the queue first (lowest
    distance, then lowest cell index).

    Returns float64 distances (0 on targets, Inf where no target is within
    max_distance, including barrier cells) and int32 source indices (-1
    where no target is within reach).
    """
    height, width = is_target.shape
    diagonal = cell_size * np.sqrt(2.0)
    distance = np.full((height, width), np.inf)
    source = np.full((height, width) if track_source else (1, 1), -1, dtype=np.int32)

    # Seed the queue with target cells only where they border a cell the
    # search can enter: interior target cells add nothing, and on England
    # there are hundreds of millions of them.
    heap = [(0.0, np.int64(0))]
    heap.pop()
    for row in range(height):
        for col in range(width):
            if is_target[row, col]:
                distance[row, col] = 0.0
                if track_source:
                    source[row, col] = row * width + col
                if _borders_open_cell(is_target, is_barrier, row, col):
                    heap.append((0.0, np.int64(row * width + col)))
    # Every seed has priority 0, so the list is already a valid heap.

    while len(heap) > 0:
        dist, index = heapq.heappop(heap)
        row, col = index // width, index % width
        if dist > distance[row, col]:
            continue  # a shorter path to this cell was found after it was queued
        for d_row in range(-1, 2):
            for d_col in range(-1, 2):
                if d_row == 0 and d_col == 0:
                    continue
                r, c = row + d_row, col + d_col
                if r < 0 or r >= height or c < 0 or c >= width or is_barrier[r, c]:
                    continue
                if block_corners and d_row != 0 and d_col != 0 and is_barrier[row + d_row, col] \
                        and is_barrier[row, col + d_col]:
                    continue  # squeezing between two barrier cells that touch at a corner
                new_dist = dist + (diagonal if d_row != 0 and d_col != 0 else cell_size)
                if new_dist <= max_distance and new_dist < distance[r, c]:
                    distance[r, c] = new_dist
                    if track_source:
                        source[r, c] = source[row, col]
                    heapq.heappush(heap, (new_dist, np.int64(r * width + c)))
    return distance, source


def surface_distance(
    target_mask: np.ndarray, barrier_mask: np.ndarray, cell_size: float, max_distance: float,
    nodata_barrier: bool = True, block_corners: bool = True,
) -> np.ndarray:
    """Distance from each valid cell to the nearest target cell, travelling
    around barrier cells (surface spread: fire on the ground cannot cross
    water, rock or bare sediment), up to max_distance.

    A cell that is both target and barrier counts as target.

    Args:
        target_mask, barrier_mask: uint8 masks (1 / 0 / 255) on one grid.
        cell_size: cell width in metres (square cells).
        max_distance: cap in metres (config max_surface_distance_m).
        nodata_barrier: if True (decided 2026-12-02, config nodata_barrier),
            paths may not enter NoData cells of target_mask. With the
            buffered clip, remaining NoData is mostly sea and unmapped
            estuary, which otherwise opened false routes (Southend Pier
            reached saltmarsh 7.1 km away across NoData). If False, NoData is
            passable, as in R's terra::gridDist; kept for comparison.
        block_corners: if True (decided 2026-12-15, config
            block_barrier_corners), paths may not step diagonally between
            two barrier cells (NoData included, if nodata_barrier) that
            touch only at a corner. If False, they may, as in gridDist.

    Returns:
        float32 distances in metres; NaN on NoData; Inf on barrier cells,
        cut-off cells and cells beyond the cap.
    """
    if target_mask.shape != barrier_mask.shape:
        raise ValueError("target_mask and barrier_mask must share the same grid.")
    is_target = target_mask == 1
    is_barrier = (barrier_mask == 1) & ~is_target
    if nodata_barrier:
        # All masks come from one LCM raster, so target_mask's NoData is the
        # raster's NoData. Rows/columns beyond the raster edge are already
        # impassable in the path search.
        is_barrier |= target_mask == MASK_NODATA
    distance, _ = _capped_path_distance(is_target, is_barrier, float(cell_size), float(max_distance), block_corners)
    distance = distance.astype(np.float32)
    distance[target_mask == MASK_NODATA] = np.nan
    return distance


def surface_nearest(
    target_mask: np.ndarray, barrier_mask: np.ndarray, cell_size: float, max_distance: float,
    nodata_barrier: bool = True, block_corners: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """surface_distance(), plus which target cell each cell is nearest to.

    For the vegetation side of the RUI types (decided 2026-12-16): a
    vegetation cell in reach takes the RUI type of the nearest settlement
    cell. Recording that cell once lets any definition give vegetation its
    type by lookup, instead of a path search per type and definition.
    Unlike intermix.label_vegetation(), a tie between settlement cells of
    different types is not settled by type order: the cell found first wins
    whatever the definition (accepted 2026-12-21).

    Args: as surface_distance(). Rasters above 2^31 cells are refused.

    Returns:
        float32 distances (as surface_distance()) and int32 flat indices
        (row * width + col) of the nearest target cell; -1 on NoData,
        barrier and cut-off cells and beyond the cap.
    """
    if target_mask.shape != barrier_mask.shape:
        raise ValueError("target_mask and barrier_mask must share the same grid.")
    if target_mask.size >= 2**31:
        raise ValueError("Raster too large for int32 cell indices.")
    is_target = target_mask == 1
    is_barrier = (barrier_mask == 1) & ~is_target
    if nodata_barrier:
        is_barrier |= target_mask == MASK_NODATA
    distance, source = _capped_path_distance(is_target, is_barrier, float(cell_size), float(max_distance),
                                             block_corners, True)
    distance = distance.astype(np.float32)
    nodata = target_mask == MASK_NODATA
    distance[nodata] = np.nan
    source[nodata] = -1
    return distance, source


def straight_distance(target_mask: np.ndarray, cell_size: float) -> np.ndarray:
    """Straight-line (Euclidean) distance from each valid cell to the nearest
    target cell, ignoring barriers (spotting: embers cross water and gaps).

    Uncapped: the exact Euclidean distance transform is fast, unlike the
    path search.

    Returns:
        float32 distances in metres; NaN on NoData; Inf on every valid cell
        if the mask has no target cells.
    """
    is_target = target_mask == 1
    if not is_target.any():
        distance = np.full(target_mask.shape, np.inf, dtype=np.float32)
    else:
        # Distance from each non-zero cell to the nearest zero (target) cell.
        distance = ndimage.distance_transform_edt(~is_target, sampling=cell_size).astype(np.float32)
    distance[target_mask == MASK_NODATA] = np.nan
    return distance


def surface_distances(
    target_masks: dict[str, np.ndarray], barrier_mask: np.ndarray, cell_size: float, max_distance: float,
    nodata_barrier: bool = True, block_corners: bool = True,
) -> dict[str, np.ndarray]:
    """Surface distance to each named target mask, around the same barriers."""
    return {
        name: surface_distance(mask, barrier_mask, cell_size, max_distance, nodata_barrier, block_corners)
        for name, mask in target_masks.items()
    }


def straight_distances(target_masks: dict[str, np.ndarray], cell_size: float) -> dict[str, np.ndarray]:
    """Straight-line distance to each named target mask."""
    return {name: straight_distance(mask, cell_size) for name, mask in target_masks.items()}
