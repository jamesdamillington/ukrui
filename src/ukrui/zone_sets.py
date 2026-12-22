"""Uniform zones: British National Grid squares (zone sets, 2026-12-22;
wiki Validation, "Zones and the MAUP").

Squares are generated in code on the BNG lattice, so with LCM's 25 m cells
(also on the lattice) a 1 km square holds exactly 40 x 40 cells and a 500 m
square 20 x 20. Every square that overlaps the study area is a zone, but
only its part inside the study area is counted: squares on the coast lose
the sea, and squares on the Welsh and Scottish borders lose the land beyond
(decided 2026-12-22; fire data are England-only). Each square records its
area inside the study area, so the analysis can weight squares or drop
those with little land; no threshold is applied here.

Clipping squares directly against England's boundary (1.25 million
vertices) would traverse the whole boundary once per edge square. Instead
the boundary is first cut into blocks (default 20 km, one rectangle clip
each, about 25 ms on England), and each edge square is then clipped against
its block's piece only. Squares wholly inside the study area are kept whole
without clipping.

IDs are OS grid references of each square's south-west corner, e.g.
TQ3080 for a 1 km square and TQ3080NE for the north-east 500 m quadrant of
it (OS's quadrant convention, as in TQ38NE for a 5 km square).
"""

import math

import geopandas as gpd
import numpy as np
import shapely
from shapely.geometry import MultiPolygon

BNG_EPSG = 27700

# BNG covers 0-700 km east and 0-1,300 km north, in 100 km squares named by
# two letters from a 5 x 5 alphabet without I.
BNG_MAX_EASTING = 700_000
BNG_MAX_NORTHING = 1_300_000


def _letters(easting: int, northing: int) -> str:
    """The two letters of the 100 km square holding a point (standard OS
    formula: the first letter names the 500 km square, the second the
    100 km square within it; letters skip I)."""
    e100, n100 = easting // 100_000, northing // 100_000
    first = (19 - n100) - (19 - n100) % 5 + (e100 + 10) // 5
    second = (19 - n100) * 5 % 25 + e100 % 5
    return "".join(chr(65 + i + (i > 7)) for i in (first, second))  # +1 past H skips I


def bng_reference(easting: int, northing: int, size_m: int) -> str:
    """OS grid reference of the square of size_m whose south-west corner is
    (easting, northing).

    Sizes that are powers of ten (1 m to 100 km) give letters plus one
    digit pair per tenfold step (TQ, TQ38, TQ3080, ...). Half sizes (5 km,
    500 m, 50 m, ...) give the reference of the square twice the size plus
    its quadrant (SW, SE, NW, NE).

    Raises:
        ValueError: if the corner is not on the square's lattice, lies
            outside the BNG, or size_m is neither a power of ten nor half of
            one.
    """
    if easting % size_m or northing % size_m:
        raise ValueError(f"({easting}, {northing}) is not a corner of the {size_m} m lattice.")
    if not (0 <= easting < BNG_MAX_EASTING and 0 <= northing < BNG_MAX_NORTHING):
        raise ValueError(f"({easting}, {northing}) is outside the British National Grid.")
    digits = math.log10(100_000 / size_m)
    if digits == int(digits) and 0 <= digits <= 5:
        digits = int(digits)
        if digits == 0:
            return _letters(easting, northing)
        step = 10 ** (5 - digits)  # metres per digit
        e = (easting % 100_000) // step
        n = (northing % 100_000) // step
        return f"{_letters(easting, northing)}{e:0{digits}d}{n:0{digits}d}"
    if size_m * 2 <= 100_000 and math.log10(100_000 / (size_m * 2)).is_integer():
        parent = size_m * 2
        corner_e, corner_n = easting - easting % parent, northing - northing % parent
        quadrant = ("N" if northing - corner_n else "S") + ("E" if easting - corner_e else "W")
        return bng_reference(corner_e, corner_n, parent) + quadrant
    raise ValueError(f"No grid reference for {size_m} m squares: use a power of ten or half of one.")


def _polygonal(geometry):
    """The polygon parts of a geometry (clipping can leave lines or points
    where the boundary touches a square's edge), or None if it has none."""
    if geometry is None or geometry.is_empty:
        return None
    if geometry.geom_type in ("Polygon", "MultiPolygon"):
        return geometry
    polygons = []
    for part in shapely.get_parts(geometry):
        if part.geom_type == "Polygon":
            polygons.append(part)
        elif part.geom_type == "MultiPolygon":
            polygons.extend(shapely.get_parts(part))
    if not polygons:
        return None
    return polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)


def _lattice(bounds, step: int) -> tuple[np.ndarray, np.ndarray]:
    """South-west corners of the step-sized squares covering bounds."""
    xmin, ymin, xmax, ymax = bounds
    xs = np.arange(math.floor(xmin / step) * step, xmax, step, dtype=np.int64)
    ys = np.arange(math.floor(ymin / step) * step, ymax, step, dtype=np.int64)
    e, n = np.meshgrid(xs, ys)
    return e.ravel(), n.ravel()


def bng_squares(area: gpd.GeoDataFrame, size_m: int, id_name: str = "bng_ref",
                block_m: int | None = None) -> gpd.GeoDataFrame:
    """BNG squares of size_m overlapping the study area, clipped to it.

    Args:
        area: the study area, one (multi)polygon row in BNG (EPSG:27700),
            e.g. the study_area layer of study_area.gpkg (already dissolved;
            not dissolved here, as that is slow on England's boundary).
        size_m: square side in metres; a power of ten or half of one, for
            the grid reference.
        id_name: name of the grid reference column.
        block_m: block size for cutting the boundary; a multiple of size_m,
            by default the smallest multiple of at least 20 km.

    Returns:
        GeoDataFrame, one row per square with any area inside the study
        area: id_name, easting and northing of the south-west corner,
        square_area_ha (the whole square), area_ha (inside the study area)
        and the clipped polygon as geometry (the counting zone). Sorted by
        northing, then easting.
    """
    if len(area) != 1:
        raise ValueError("The study area must be one dissolved row (ukrui.clip.study_area()).")
    if area.crs is None or area.crs.to_epsg() != BNG_EPSG:
        raise ValueError("BNG squares need the study area in British National Grid (EPSG:27700).")
    block_m = block_m or size_m * math.ceil(20_000 / size_m)
    if block_m % size_m:
        raise ValueError(f"block_m ({block_m}) must be a multiple of size_m ({size_m}).")
    boundary = area.geometry.iloc[0]
    shapely.prepare(boundary)

    per_block = block_m // size_m
    offsets = np.arange(per_block, dtype=np.int64) * size_m
    rows = []  # (easting array, northing array, geometry array) per block
    block_e, block_n = _lattice(boundary.bounds, block_m)
    blocks = shapely.box(block_e, block_n, block_e + block_m, block_n + block_m)
    for be, bn, block, inside in zip(block_e, block_n, blocks, shapely.contains(boundary, blocks)):
        e, n = np.meshgrid(be + offsets, bn + offsets)
        e, n = e.ravel(), n.ravel()
        squares = shapely.box(e, n, e + size_m, n + size_m)
        if inside:  # every square of the block whole
            rows.append((e, n, squares))
            continue
        if not shapely.intersects(boundary, block):
            continue
        # Edge block: clip the boundary to it once, then test and clip its
        # squares against that small piece.
        piece = _polygonal(shapely.clip_by_rect(boundary, be, bn, be + block_m, bn + block_m))
        if piece is None:
            continue
        shapely.prepare(piece)
        whole = shapely.contains(piece, squares)
        edge = shapely.intersects(piece, squares) & ~whole
        clipped = np.array([_polygonal(g) for g in shapely.intersection(squares[edge], piece)], dtype=object)
        keep = np.array([g is not None and g.area > 0 for g in clipped], dtype=bool)
        rows.append((np.concatenate([e[whole], e[edge][keep]]), np.concatenate([n[whole], n[edge][keep]]),
                     np.concatenate([squares[whole], clipped[keep]])))

    if not rows:
        raise ValueError("No square overlaps the study area.")
    easting = np.concatenate([r[0] for r in rows])
    northing = np.concatenate([r[1] for r in rows])
    geometry = np.concatenate([r[2] for r in rows])
    zones = gpd.GeoDataFrame({
        id_name: [bng_reference(int(e), int(n), size_m) for e, n in zip(easting, northing)],
        "easting": easting,
        "northing": northing,
        "square_area_ha": size_m * size_m / 10_000,
        "area_ha": shapely.area(geometry) / 10_000,
    }, geometry=geometry, crs=area.crs)
    return zones.sort_values(["northing", "easting"], ignore_index=True)


def whole_squares(zones: gpd.GeoDataFrame, size_m: int) -> gpd.GeoDataFrame:
    """The same zones as whole squares (for maps), from their corners."""
    e, n = zones["easting"].to_numpy(), zones["northing"].to_numpy()
    return zones.set_geometry(shapely.box(e, n, e + size_m, n + size_m))


def check_squares_hold_whole_cells(grid, size_m: int) -> None:
    """Check that squares of size_m on the BNG lattice hold whole raster
    cells: the square size is a whole number of cells and the raster's
    corner lies on the cell lattice from the BNG origin (true of LCM's 25 m
    product). Otherwise every square would split cells along its edges.

    Args:
        grid: the raster's ukrui.io.Grid (square north-up cells, metres).
        size_m: square side in metres.

    Raises:
        ValueError: if either condition fails.
    """
    cell = grid.cell_size
    if size_m % cell:
        raise ValueError(f"{size_m} m squares do not hold whole {cell:g} m cells.")
    x0, y0 = grid.transform.c, grid.transform.f
    if x0 % cell or y0 % cell:
        raise ValueError(f"The raster's corner ({x0:g}, {y0:g}) is not on the {cell:g} m lattice from the BNG origin, "
                         "so squares would split cells.")

