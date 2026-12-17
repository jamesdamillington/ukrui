"""Do zone boundaries (e.g. LSOAs) follow the edges of settlements?

Part of the modifiable areal unit problem (MAUP): if boundaries follow
settlement edges, a settlement and the vegetation facing it fall in different
zones, and zone summaries miss the interface between them (wiki: Validation,
"Zones and the MAUP").

The urban edge is the set of cell sides shared by a settlement cell and a
vegetation cell, as in edges.py. Two measures:

    - split share: share of those sides whose two cells lie in different zones;
    - near share: share of edge settlement cells within a given distance of a
      zone boundary.

Boundaries are dense in towns, so some coincide with edges by chance. The
comparison is the same edge moved a random distance and direction, which keeps
its shape and, if the move is short, the local density of boundaries.
"""

import numpy as np
from scipy.ndimage import distance_transform_edt

from ukrui.edges import _SIDES, _neighbour


def edge_side_cells(settlement: np.ndarray, vegetation: np.ndarray) -> list[tuple]:
    """Settlement cells facing vegetation, for each of the four sides.

    Args:
        settlement, vegetation: uint8 masks (1 / 0 / 255) on the same grid.

    Returns:
        One (rows, cols, dy, dx) per side: the settlement cells, and the
        offset from them to the vegetation cell they face.
    """
    if settlement.shape != vegetation.shape:
        raise ValueError("settlement and vegetation must share the same grid.")
    is_settlement, is_vegetation = settlement == 1, vegetation == 1
    return [
        (*np.nonzero(is_settlement & _neighbour(is_vegetation, dy, dx, False)), dy, dx)
        for dy, dx in _SIDES
    ]


def boundary_distance(zones: np.ndarray, cell_size: float) -> np.ndarray:
    """Distance in metres from each cell to the nearest cell with a side on a
    zone boundary (0 on those cells).

    Args:
        zones: integer zone number of each cell, 0 outside all zones. The
            outer limit of the zones counts as a boundary.
    """
    on_boundary = np.zeros(zones.shape, dtype=bool)
    across, down = zones[:, :-1] != zones[:, 1:], zones[:-1] != zones[1:]
    on_boundary[:, :-1] |= across
    on_boundary[:, 1:] |= across
    on_boundary[:-1] |= down
    on_boundary[1:] |= down
    if not on_boundary.any():
        return np.full(zones.shape, np.inf)
    return distance_transform_edt(~on_boundary) * cell_size


def _zone_at(zones: np.ndarray, rows: np.ndarray, cols: np.ndarray) -> np.ndarray:
    """Zone number at each position, 0 beyond the raster."""
    inside = (rows >= 0) & (rows < zones.shape[0]) & (cols >= 0) & (cols < zones.shape[1])
    out = np.zeros(rows.shape, dtype=zones.dtype)
    out[inside] = zones[rows[inside], cols[inside]]
    return out


def split_share(sides: list[tuple], zones: np.ndarray, shift: tuple[int, int] = (0, 0)) -> float:
    """Share of edge sides whose two cells lie in different zones.

    Args:
        sides: from edge_side_cells().
        zones: integer zone number of each cell, 0 outside all zones; sides
            with either cell outside are left out.
        shift: rows and columns to move the edge by before comparing.
    """
    split = total = 0
    for rows, cols, dy, dx in sides:
        rows, cols = rows + shift[0], cols + shift[1]
        own, facing = _zone_at(zones, rows, cols), _zone_at(zones, rows + dy, cols + dx)
        valid = (own > 0) & (facing > 0)
        total += valid.sum()
        split += (valid & (own != facing)).sum()
    return split / total if total else np.nan


def near_share(
    edge_cells: tuple[np.ndarray, np.ndarray], distance: np.ndarray, zones: np.ndarray,
    within_m: float, shift: tuple[int, int] = (0, 0),
) -> float:
    """Share of edge cells within within_m of a zone boundary.

    Args:
        edge_cells: (rows, cols) of the edge's settlement cells, each once.
        distance: from boundary_distance().
        zones: as for split_share(); cells outside all zones are left out.
        shift: rows and columns to move the edge by before comparing.
    """
    rows, cols = edge_cells[0] + shift[0], edge_cells[1] + shift[1]
    inside = _zone_at(zones, rows, cols) > 0
    if not inside.any():
        return np.nan
    return float((distance[rows[inside], cols[inside]] <= within_m).mean())


def random_shifts(
    n: int, min_m: float, max_m: float, cell_size: float, rng: np.random.Generator
) -> list[tuple[int, int]]:
    """n random moves of min_m to max_m in any direction, in (rows, cols)."""
    angle = rng.uniform(0, 2 * np.pi, n)
    cells = rng.uniform(min_m, max_m, n) / cell_size
    return [(round(r * np.sin(a)), round(r * np.cos(a))) for r, a in zip(cells, angle)]
