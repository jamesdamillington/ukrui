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



def isolation_layers(
    ids: np.ndarray, cell_size: float, min_ha: float, small_ha: float, town_ha: list[float]
) -> dict[str, np.ndarray]:
    """Distance from each small settlement to the nearest town, on its cells:
    the isolated test as a layer, so any distance threshold (and the nearby
    condition, a distance to a smaller town) can be applied later without
    recomputing (pipeline layer settlement_isolation, 2026-12-21).

    Args:
        ids, cell_size, min_ha, small_ha: as settlement_isolation().
        town_ha: town minimum sizes, one layer each.

    Returns:
        "town_<size>ha" -> float32 distance in metres on the cells of
        settlements from min_ha up to small_ha (Inf if there is no such
        town), NaN on all other cells. Isolated under (size, distance) is
        layer > distance.
    """
    table = settlement_isolation(ids, cell_size, min_ha, small_ha, town_ha)
    layers = {}
    for size in town_ha:
        by_id = np.full(int(ids.max()) + 1, np.nan, dtype=np.float32)
        by_id[table["id"].to_numpy()] = table[f"distance_to_{size:g}ha_m"].to_numpy()
        by_id[0] = np.nan  # 0 = not a built patch
        layers[f"town_{size:g}ha"] = by_id[ids]
    return layers

def isolated_cells(
    ids: np.ndarray, cell_size: float, min_ha: float, max_ha: float, town_ha: float, distance_m: float,
    nearby_ha: float | None = None, nearby_m: float | None = None,
) -> np.ndarray:
    """Cells of settlements from min_ha up to (not including) max_ha that are
    more than distance_m from the nearest settlement of at least town_ha.

    With nearby_ha and nearby_m (a candidate extra condition, 2026-12-16), a
    settlement less than nearby_m from one of at least nearby_ha is not
    isolated either, so a hamlet beside a large village is left out.

    Near the raster edge a town outside it is not seen, so a settlement within
    distance_m of the edge may be called isolated wrongly. The clip's 5 km
    buffer prevents this for distances up to 5 km only.

    Returns:
        boolean array.
    """
    if (nearby_ha is None) != (nearby_m is None):
        raise ValueError("Give both nearby_ha and nearby_m, or neither.")
    sizes = [town_ha] if nearby_ha is None else sorted({town_ha, nearby_ha})
    table = settlement_isolation(ids, cell_size, min_ha, max_ha, sizes)
    is_isolated = table[f"distance_to_{town_ha:g}ha_m"] > distance_m
    if nearby_ha is not None:
        is_isolated &= table[f"distance_to_{nearby_ha:g}ha_m"] >= nearby_m
    isolated_ids = np.zeros(int(ids.max()) + 1, dtype=bool)
    isolated_ids[table["id"][is_isolated]] = True
    return isolated_ids[ids]


def isolated_by_rule(
    ids: np.ndarray, cell_size: float, min_ha: float, rule: dict, use_nearby: bool | None = None
) -> np.ndarray:
    """isolated_cells() with the default values of config neighbourhood:
    isolated. use_nearby turns the extra condition on or off; None follows
    the config."""
    nearby = rule["nearby_settlement"]
    if use_nearby is None:
        use_nearby = nearby["use_by_default"]
    extra = {"nearby_ha": nearby["min_ha"], "nearby_m": nearby["distance_m"]} if use_nearby else {}
    return isolated_cells(
        ids, cell_size, min_ha, rule["max_settlement_ha"], rule["default_town_min_ha"],
        rule["default_distance_m"], **extra,
    )
