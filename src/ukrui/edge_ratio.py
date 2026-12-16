"""Edge ratio: how interleaved settlement and vegetation are around each cell.

Candidate intermix measure (direction decided 2026-12-16, rule still to be
set; wiki: RUI definition). For each cell:

    edge ratio = settlement-vegetation edge length in a circular window
                 / window diameter

The diameter is the length of a straight edge through the window's centre, so
a clean edge gives about 1, or less for cells further from it. Fingers, gaps
and scattered clusters give more. Small compact settlements wholly inside the
window also give more, so the ratio alone does not identify intermix.

Edge length is not a plain count of cell sides, which makes a diagonal edge
41% too long. Touching settlement-vegetation pairs are counted in four
directions (across sides, and across both diagonals) and combined with the
Cauchy-Crofton formula, which keeps a straight edge at any angle within about
5% of its true length:

    length = pi / 8 * cell size * (side pairs + diagonal pairs / sqrt(2))

Windows cut by NoData or the raster edge hold less edge, so their ratio is
too low; check focal_valid_fraction there.
"""

import numpy as np

from ukrui import MASK_NODATA
from ukrui.edges import _neighbour
from ukrui.focal import _half_widths, _window_counts, focal_radius_name, focal_window

_SIDES = ((-1, 0), (1, 0), (0, -1), (0, 1))
_DIAGONALS = ((-1, -1), (-1, 1), (1, -1), (1, 1))


def _pairs(settlement: np.ndarray, vegetation: np.ndarray, offsets) -> np.ndarray:
    """Number of vegetation cells (0-4) at the given offsets from each
    settlement cell; 0 on all other cells."""
    count = np.zeros(settlement.shape, dtype=np.uint8)
    for dy, dx in offsets:
        count += settlement & _neighbour(vegetation, dy, dx, False)
    return count


def edge_ratio(
    settlement: np.ndarray, vegetation: np.ndarray, radii_m: list[float], cell_size: float
) -> dict[str, np.ndarray]:
    """Edge ratio at each radius, named "r<radius>m".

    Args:
        settlement: uint8 settlement mask for one minimum size (1 / 0 / 255).
        vegetation: uint8 vegetation mask for one composite (1 / 0 / 255).
        radii_m: window radii in metres.
        cell_size: cell size in metres.

    Returns:
        name -> float32 ratio on valid cells, NaN on NoData cells.

    Raises:
        ValueError: if the grids differ or the masks overlap.
    """
    if settlement.shape != vegetation.shape:
        raise ValueError("settlement and vegetation must share the same grid.")
    is_settlement, is_vegetation = settlement == 1, vegetation == 1
    if np.any(is_settlement & is_vegetation):
        raise ValueError("Settlement and vegetation cells overlap; edge_ratio() assumes they are disjoint.")
    sides = _pairs(is_settlement, is_vegetation, _SIDES)
    diagonals = _pairs(is_settlement, is_vegetation, _DIAGONALS)

    ratios = {}
    for radius_m in radii_m:
        window = focal_window(radius_m, cell_size)
        half_widths = _half_widths(window)
        length_cells = np.pi / 8 * (
            _window_counts(sides, half_widths) + _window_counts(diagonals, half_widths) / np.sqrt(2)
        )
        # Diameter in whole cells (e.g. 21 for 250 m at 25 m), because that is
        # how many cells of a straight edge the window holds.
        ratio = (length_cells / window.shape[0]).astype(np.float32)
        ratio[settlement == MASK_NODATA] = np.nan
        ratios[focal_radius_name(radius_m)] = ratio
    return ratios
