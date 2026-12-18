"""Candidate classic interface test for settlement cells (wiki: RUI definition).

A settlement cell is a classic interface candidate when it is within surface
reach d of a vegetation patch of at least L ha (large_patch_ha, swept at 50,
100, 500, decided 2026-12-18), or of any patch (L = 0: pass
surface_distance_vegetation as the first layer, as Pereira et al. 2018 use
no minimum). The label order (island, isolated, intermix before classic) is
applied later, so classic is what remains of these candidates.

Not Schug et al. (2023): their 2.4 km is a straight-line ember distance and
their large patch a density-based area (5 km2 over 75% vegetation), not a
patch of touching cells. A Schug-style rule is to be built separately as a
benchmark.

Why a separate distance layer: surface_distance_vegetation measures to the
nearest patch of any size, so a small patch nearer than a large one hides
it. Distances are therefore computed to the cells of patches of at least L,
one layer per composite and L. Because the masks are nested (every patch of
at least 100 ha is also at least 50 ha), distance never falls as L rises.

Surface spread only: distances go around barriers. Provisional, like the
other sub-type rules, until the fire sweep.
"""

import numpy as np

from ukrui import MASK_NODATA

NOT_CLASSIC = 0  # not settlement, NoData, or no patch of the smallest L within d


def large_patch_layer_name(min_ha: float) -> str:
    """Layer name for one minimum patch size, e.g. "patch_50ha"."""
    return f"patch_{min_ha:g}ha"


def large_patch_mask(vegetation: np.ndarray, patch_area: np.ndarray, min_ha: float) -> np.ndarray:
    """Vegetation cells in patches of at least min_ha.

    Args:
        vegetation: uint8 vegetation mask of one composite (1 / 0 / 255).
        patch_area: float patch area in ha of the same composite; NaN where
            not a patch cell.
        min_ha: minimum patch area (inclusive).

    Returns:
        uint8 mask: 1 in a large patch, 0 otherwise, 255 where vegetation is
        NoData, so it can be a target for surface_distance().
    """
    if vegetation.shape != patch_area.shape:
        raise ValueError("vegetation and patch_area must share the same grid.")
    # NaN >= min_ha is False, so non-patch cells drop out without a warning.
    large = (vegetation == 1) & (np.nan_to_num(patch_area, nan=-1.0) >= min_ha)
    mask = large.astype(np.uint8)
    mask[vegetation == MASK_NODATA] = MASK_NODATA
    return mask


def classic_levels(
    settlement: np.ndarray, large_patch_distances: list[np.ndarray], min_has: list[float], reach_m: float
) -> np.ndarray:
    """The largest patch size threshold each settlement cell has within reach.

    Args:
        settlement: uint8 settlement mask (1 / 0 / 255) for one minimum
            settlement size.
        large_patch_distances: surface distance in metres to patches of at
            least each value in min_has, in the same order.
        min_has: increasing patch size thresholds in ha (large_patch_ha).
        reach_m: surface reach d in metres (inclusive).

    Returns:
        uint8: 0 not a candidate; k when patches of at least min_has[k - 1]
        are within d. Classic under min_has[i] is therefore every cell >=
        i + 1.
    """
    if list(min_has) != sorted(min_has):
        raise ValueError("min_has must be increasing.")
    if len(large_patch_distances) != len(min_has):
        raise ValueError("one distance layer is needed per value in min_has.")
    # Nested masks make distance non-decreasing in L, so the count of
    # thresholds within reach is the largest one met. NaN and Inf count as
    # out of reach.
    within = [np.nan_to_num(d, nan=np.inf) <= reach_m for d in large_patch_distances]
    levels = np.sum(within, axis=0)
    return np.where(settlement == 1, levels, NOT_CLASSIC).astype(np.uint8)
