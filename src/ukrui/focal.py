"""Focal vegetation share in circular windows, and each window's valid fraction.

Port of focal_window(), focal_share(), focal_valid_fraction() and their
pipeline helpers in R/neighbourhood.R. Decided 2026-12-01: NoData is left
out of the denominator, but water and other barrier cells stay in it, and
each window's valid-cell fraction is stored for flagging. Cells beyond the
raster edge count as NoData.

Window counts are exact integers. A circular window is a stack of horizontal
runs, so the count over a window is a sum, over its 2r + 1 rows, of
differences of per-row running totals: about 41 operations per cell for a
500 m window (r = 20 cells) rather than 1,257 for a direct sum, and no
floating-point error, unlike FFT convolution.
"""

import numba
import numpy as np

from ukrui import MASK_NODATA


def disk(radius_cells: float) -> np.ndarray:
    """Boolean disk of cells whose centre lies within radius_cells of the
    centre cell (dx^2 + dy^2 <= r^2), (2 floor(r) + 1) cells square. The one
    circle used everywhere: focal windows (focal_window()), and the
    structuring elements for road footprints (ukrui.roads) and water
    bridges (ukrui.settlements)."""
    r = int(np.floor(radius_cells))
    offsets = np.arange(-r, r + 1)
    dy, dx = np.meshgrid(offsets, offsets, indexing="ij")
    return dx**2 + dy**2 <= radius_cells**2


def focal_window(radius_m: float, cell_size: float) -> np.ndarray:
    """Circular window as a boolean matrix: cells whose centre lies within
    radius_m of the centre cell (disk() of radius_m / cell_size cells), as
    terra::focalMat(type = "circle") selects them (checked 2026-12-14: 49, 317
    and 1,257 cells for 100, 250 and 500 m at 25 m)."""
    return disk(radius_m / cell_size)


def _half_widths(window: np.ndarray) -> np.ndarray:
    """Half-width (cells either side of the centre column) of each window row."""
    return ((window.sum(axis=1) - 1) // 2).astype(np.int64)


@numba.njit(parallel=True, cache=True)
def _window_counts(values, half_widths):
    """Sum of values in each cell's window: the number of 1s for a 0/1 array.
    values is a 2D uint8 array of 0/1 or small counts (edge_ratio.py);
    half_widths gives each window row's half-width, top row first. Cells
    beyond the raster edge count as 0."""
    height, width = values.shape
    r = (len(half_widths) - 1) // 2

    # Running total along each row: totals[y, x] = sum of values[y, :x].
    totals = np.zeros((height, width + 1), dtype=np.int32)
    for y in numba.prange(height):
        running = 0
        for x in range(width):
            running += values[y, x]
            totals[y, x + 1] = running

    counts = np.zeros((height, width), dtype=np.int32)
    for y in numba.prange(height):
        for k in range(2 * r + 1):
            row = y + k - r
            if row < 0 or row >= height:
                continue
            half = half_widths[k]
            for x in range(width):
                left = max(x - half, 0)
                right = min(x + half, width - 1)
                counts[y, x] += totals[row, right + 1] - totals[row, left]
    return counts


def focal_valid_count(mask: np.ndarray, window: np.ndarray) -> np.ndarray:
    """Number of valid (non-NoData) cells in each cell's window, int32. Not
    masked: defined on NoData centre cells too."""
    return _window_counts((mask != MASK_NODATA).view(np.uint8), _half_widths(window))


def focal_share(mask: np.ndarray, window: np.ndarray, valid_count: np.ndarray | None = None) -> np.ndarray:
    """Share (0-1) of a set among the valid cells of each cell's window.

    Args:
        mask: uint8 mask (1 / 0 / 255).
        window: from focal_window().
        valid_count: focal_valid_count(mask, window); pass it so that several
            masks with the same NoData (all from one LCM raster) share it.

    Returns:
        float32 share on valid cells, NaN on NoData cells.
    """
    if valid_count is None:
        valid_count = focal_valid_count(mask, window)
    in_set = _window_counts((mask == 1).view(np.uint8), _half_widths(window))
    # A valid centre cell is in its own window, so valid_count >= 1 there;
    # NoData centres (possibly 0/0) are set to NaN afterwards.
    with np.errstate(invalid="ignore", divide="ignore"):
        share = (in_set / valid_count).astype(np.float32)
    share[mask == MASK_NODATA] = np.nan
    return share


def focal_valid_fraction(mask: np.ndarray, window: np.ndarray, valid_count: np.ndarray | None = None) -> np.ndarray:
    """Fraction of each cell's window that is valid (not NoData, not beyond
    the raster edge), for flagging zones with mostly-NoData windows. float32,
    NaN on NoData cells."""
    if valid_count is None:
        valid_count = focal_valid_count(mask, window)
    fraction = (valid_count / window.sum()).astype(np.float32)
    fraction[mask == MASK_NODATA] = np.nan
    return fraction


def focal_radius_name(radius_m: float) -> str:
    """Layer name for one radius, as in R: "r100m"."""
    return f"r{radius_m:g}m"


def focal_shares(masks: dict[str, np.ndarray], radii_m: list[float], cell_size: float) -> dict[str, np.ndarray]:
    """Focal share of every mask at every radius, named "<mask>__r<radius>m"
    (e.g. "veg_all__r250m"), radius by radius as in R. The valid count is
    computed once per radius and shared, since every mask from one LCM raster
    has the same NoData."""
    first = next(iter(masks.values()))
    shares = {}
    for radius_m in radii_m:
        window = focal_window(radius_m, cell_size)
        valid_count = focal_valid_count(first, window)
        for name, mask in masks.items():
            shares[f"{name}__{focal_radius_name(radius_m)}"] = focal_share(mask, window, valid_count)
    return shares


def focal_valid_fractions(mask: np.ndarray, radii_m: list[float], cell_size: float) -> dict[str, np.ndarray]:
    """Valid fraction of the window at every radius, named "r<radius>m"."""
    return {
        focal_radius_name(radius_m): focal_valid_fraction(mask, focal_window(radius_m, cell_size))
        for radius_m in radii_m
    }
