"""Patches: connected groups of mask cells, and their area.

Port of patch_ids() and patch_area() in R/patches.R. Design and reasons in
docs/wiki/RUI definition.md ("Neighbourhood stage").

Labelling uses scipy.ndimage.label, which replaces
landscapemetrics::get_patches(): in the England timing test (2026-12-14)
get_patches() exceeded 64 GB on one vegetation layer. ndimage.label works on
a 1-byte boolean array and writes 4-byte ids, so England (618M cells) needs
about 0.6 GB in and 2.5 GB out.
"""

import numpy as np
from scipy import ndimage

# Cells joined in 4 directions (rook: shared sides) or 8 (queen: sides and
# corners). 8 is the default, matching landscapemetrics (decided 2026-12-01).
_STRUCTURES = {
    4: ndimage.generate_binary_structure(2, 1),
    8: ndimage.generate_binary_structure(2, 2),
}


def patch_ids(mask: np.ndarray, directions: int = 8) -> tuple[np.ndarray, int]:
    """Label touching mask cells with value 1 as patches.

    Args:
        mask: 2D uint8 mask (1 = in set, 0 = other valid cell, 255 = NoData).
        directions: 4 or 8 connectivity.

    Returns:
        (ids, n): int32 array with ids 1..n on patch cells and 0 elsewhere
        (NoData included), and the number of patches. Ids are arbitrary and
        stable only within one call.
    """
    if directions not in _STRUCTURES:
        raise ValueError(f"directions must be 4 or 8, not {directions}")
    ids, n = ndimage.label(mask == 1, structure=_STRUCTURES[directions], output=np.int32)
    return ids, n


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
