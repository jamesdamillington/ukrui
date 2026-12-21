"""Urban edge: settlement cells that face vegetation across a cell side.

Decided 2026-12-01 and 2026-12-14 (wiki: RUI definition, "Edge length"):
edge length is counted as cell sides shared by a settlement cell and a
vegetation cell, times the cell size, and assigned to the settlement cell
(so, summed per LSOA, to the zone holding the settlement). Each settlement
cell stores two values:

    - sides: how many of its four sides face a vegetation cell (0-4);
    - largest patch: the area of the largest vegetation patch touching it
      by a side, so that edge against large patches (sides where the
      largest patch is at least large_patch_ha) can be taken at the
      classification step for any threshold. A cell touching both a small
      and a large patch counts all its vegetation sides against the large
      one; this needs vegetation on two sides from different patches, which
      is rare.
    - touching patch id (touching_patch_id(), added 2026-12-21): the id of
      that largest patch, so zone tables can sum edge per vegetation patch
      and R can class each piece of edge by the patch it faces (island edge
      if the patch is an island, classic edge if it is at least L and not
      an island), for any definition.

Only the four sides count: diagonal contact is not an edge, as for
enclosure. Sides facing barrier, NoData, other valid land or the raster
edge are not edges.
"""

import numpy as np

from ukrui import MASK_NODATA

# Row and column offsets of a cell's four side neighbours.
_SIDES = ((-1, 0), (1, 0), (0, -1), (0, 1))


def _neighbour(values: np.ndarray, dy: int, dx: int, fill) -> np.ndarray:
    """values shifted so that cell (y, x) holds the value at (y + dy, x + dx);
    cells whose neighbour lies beyond the raster edge get fill."""
    out = np.full_like(values, fill)
    height, width = values.shape
    out[max(-dy, 0):height - max(dy, 0), max(-dx, 0):width - max(dx, 0)] = (
        values[max(dy, 0):height - max(-dy, 0), max(dx, 0):width - max(-dx, 0)]
    )
    return out


def urban_edge(settlement: np.ndarray, patch_area: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vegetation-facing sides of each settlement cell, and the largest
    vegetation patch it touches.

    Args:
        settlement: uint8 settlement mask for one minimum size (1 =
            settlement, 0 = other valid cell, 255 = NoData).
        patch_area: float32 vegetation patch area in ha for one composite,
            NaN off patch cells (from patches.patch_area()); its non-NaN
            cells are the composite's vegetation.

    Returns:
        sides: uint8, 0-4 on settlement cells, 0 on other valid cells, 255
            on NoData, so a sum over a zone counts its edge sides (multiply
            by the cell size for metres).
        largest_patch_ha: float32, the largest touching patch's area on
            settlement cells with at least one vegetation side, NaN
            elsewhere.

    Raises:
        ValueError: if the grids differ, or a cell is both settlement and
            vegetation (the masks are assumed disjoint, as for enclosure).
    """
    if settlement.shape != patch_area.shape:
        raise ValueError("settlement and patch_area must share the same grid.")
    is_settlement = settlement == 1
    is_vegetation = ~np.isnan(patch_area)
    if np.any(is_settlement & is_vegetation):
        raise ValueError("Settlement and vegetation cells overlap; urban_edge() assumes they are disjoint.")

    sides = np.zeros(settlement.shape, dtype=np.uint8)
    largest = np.full(settlement.shape, np.nan, dtype=np.float32)
    for dy, dx in _SIDES:
        neighbour_area = _neighbour(patch_area, dy, dx, np.nan)
        faces_vegetation = is_settlement & ~np.isnan(neighbour_area)
        sides += faces_vegetation
        # fmax ignores NaN, so cells without a vegetation side stay NaN.
        np.fmax(largest, np.where(faces_vegetation, neighbour_area, np.nan), out=largest)

    sides[settlement == MASK_NODATA] = MASK_NODATA
    return sides, largest


def touching_patch_id(settlement: np.ndarray, patch_area: np.ndarray, patch_ids: np.ndarray) -> np.ndarray:
    """Id of the largest vegetation patch touching each settlement cell by a side.

    The same patch whose area urban_edge() stores as largest_patch_ha, so
    the two layers agree. Two different patches of equal area touching one
    cell are rare; the smaller id is taken so the result does not depend on
    the order sides are visited.

    Args:
        settlement: uint8 settlement mask for one minimum size (1 /
            0 / 255).
        patch_area: float32 vegetation patch area in ha for one composite,
            NaN off patch cells.
        patch_ids: integer vegetation patch ids of the same composite
            (patches.patch_ids()), 0 off patch cells.

    Returns:
        int32: the touching patch id on settlement cells with at least one
        vegetation side, 0 elsewhere (including NoData).

    Raises:
        ValueError: if the grids differ, or patch_ids and patch_area do not
            mark the same cells as patch cells.
    """
    if not (settlement.shape == patch_area.shape == patch_ids.shape):
        raise ValueError("settlement, patch_area and patch_ids must share the same grid.")
    if np.any((patch_ids > 0) != ~np.isnan(patch_area)):
        raise ValueError("patch_ids and patch_area must mark the same patch cells.")
    is_settlement = settlement == 1

    best_area = np.full(settlement.shape, -np.inf, dtype=np.float32)
    best_id = np.zeros(settlement.shape, dtype=np.int32)
    for dy, dx in _SIDES:
        neighbour_area = _neighbour(patch_area, dy, dx, np.nan)
        neighbour_id = _neighbour(patch_ids.astype(np.int32, copy=False), dy, dx, 0)
        faces = is_settlement & (neighbour_id > 0)
        larger = faces & (neighbour_area > best_area)
        # Equal area from a different patch: keep the smaller id.
        tie = faces & (neighbour_area == best_area) & (neighbour_id < best_id)
        take = larger | tie
        best_area[take] = neighbour_area[take]
        best_id[take] = neighbour_id[take]
    return best_id
