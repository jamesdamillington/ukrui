"""Isolated settlements: small, and far from any major settlement (town).

Rule for isolated interface (decided 2026-12-16; wiki: RUI definition). The
sizes and distance are in config neighbourhood: isolated. To be interface, an
isolated settlement cell must also be within reach of vegetation, which is
tested elsewhere (intermix.intermix_levels()).

Distance is straight-line, not around barriers: it describes how remote a
place is, not how fire would reach it. It is measured between the nearest
cell centres of the two settlements.
"""

import numpy as np
import pandas as pd
from scipy import ndimage
from scipy.spatial import cKDTree


def settlement_isolation(
    ids: np.ndarray, cell_size: float, min_ha: float, small_ha: float, major_ha: list[float]
) -> pd.DataFrame:
    """Distance from each small settlement to the nearest major one.

    Args:
        ids: built patch ids, 0 off patches (patches.patch_ids()).
        cell_size: metres.
        min_ha: smallest patch that counts as a settlement.
        small_ha: settlements below this size are measured.
        major_ha: candidate minimum sizes of a major settlement, each at
            least small_ha.

    Returns:
        One row per small settlement: id, area_ha, row and col (mean cell
        position), and distance_to_<size>ha_m for each major size (Inf if
        the raster has none).
    """
    if min(major_ha) < small_ha:
        raise ValueError("major_ha must be at least small_ha.")
    # Work on built cells only: far fewer than the whole raster for England.
    cells = np.flatnonzero(ids)
    cell_ids = ids.ravel()[cells]
    area_ha = np.bincount(cell_ids) * cell_size**2 / 10_000
    cell_area = area_ha[cell_ids]

    is_small = (cell_area >= min_ha) & (cell_area < small_ha)
    small_ids = cell_ids[is_small]
    rows, cols = np.unravel_index(cells[is_small], ids.shape)
    points = np.column_stack([rows, cols]) * float(cell_size)
    table = (
        pd.DataFrame({"id": small_ids, "row": rows, "col": cols})
        .groupby("id", as_index=False).mean()
        .assign(area_ha=lambda d: area_ha[d["id"]])
    )

    for size in major_ha:
        major = np.zeros(ids.shape, dtype=bool)
        major.ravel()[cells[cell_area >= size]] = True
        # Only the outline can hold the nearest cell.
        outline = np.argwhere(major & ~ndimage.binary_erosion(major))
        if len(outline) == 0:
            distance = np.full(len(points), np.inf)
        else:
            distance, _ = cKDTree(outline * float(cell_size)).query(points, workers=-1)
        nearest = pd.Series(distance).groupby(small_ids).min()
        table[f"distance_to_{size:g}ha_m"] = nearest.reindex(table["id"]).to_numpy()
    return table


def isolated_cells(
    ids: np.ndarray, cell_size: float, min_ha: float, max_ha: float, town_ha: float, distance_m: float
) -> np.ndarray:
    """Cells of settlements from min_ha up to (not including) max_ha that are
    more than distance_m from the nearest settlement of at least town_ha.

    Near the raster edge a town outside it is not seen, so a settlement within
    distance_m of the edge may be called isolated wrongly. The clip's 5 km
    buffer prevents this for distances up to 5 km only.

    Returns:
        boolean array.
    """
    table = settlement_isolation(ids, cell_size, min_ha, max_ha, [town_ha])
    far = np.zeros(int(ids.max()) + 1, dtype=bool)
    far[table["id"][table[f"distance_to_{town_ha:g}ha_m"] > distance_m]] = True
    return far[ids]
