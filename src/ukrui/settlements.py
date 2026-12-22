"""Settlements: patches of built cells of at least a minimum size, as one
mask per size, optionally joined across narrow water (water bridging,
decided 2026-12-21, wiki RUI definition, Setting axis).

Moved from ukrui.patches 2026-12-22; patch labelling and area are still
there. Every step that sizes settlements (settlement masks, settlement
patch area, isolated rule) labels them here, so all size rules see the
same places.
"""

import numpy as np
from scipy import ndimage

from ukrui import MASK_NODATA
from ukrui.focal import disk
from ukrui.patches import patch_area_by_id, patch_ids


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


def water_bridge_radius_cells(water_bridge_m: float, cell_size: float) -> int:
    """Closing radius in cells for bridging water gaps up to water_bridge_m
    wide (config water_bridge_m; see water_bridges()): a disk of radius r
    fills gaps up to about 2r cells, so r = water_bridge_m / (2 x cell size), e.g. r = 2 for 100 m
    with 25 m cells. Must be a whole number of cells, so the gap actually bridged
    is the one configured, not a rounded one."""
    radius = water_bridge_m / (2 * cell_size)
    if water_bridge_m < 0 or radius != round(radius):
        raise ValueError(f"water_bridge_m ({water_bridge_m}) must be 0 or a multiple of twice the cell size "
                         f"({2 * cell_size:g} m).")
    return int(radius)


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
    closed = ndimage.binary_closing(built, structure=disk(radius_cells), border_value=0)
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
