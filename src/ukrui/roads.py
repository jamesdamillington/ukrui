"""Major roads as land cover: built road cells between settlements become a
road class, separate from settlement.

LCM maps much of the major road network as built land (Urban 20, Suburban
21), but only in fragments, so road sections pass the minimum settlement
size, give false urban edge and join towns. Decided 2026-12-15 (wiki: RUI
definition / Major roads), for motorways and A-road dual carriageways:

1. Footprint: cells whose centre lies within footprint_half_width_m (25 m)
   of a selected OS Open Roads centreline. Only built cells in it can
   change; tunnels are dropped.
2. Within a settlement: a built footprint cell stays settlement if it lies
   inside a morphological closing (disc, radius closing_radius_m = 50 m) of
   the non-road built land, i.e. in a gap under about 100 m with built land
   on both sides; or, after that, in a hole of the settlement land made
   entirely of road cells (large junctions inside a town). Holes that also
   hold non-built cells stay road: OS Open Roads does not record overpasses
   and underpasses well, so within settlements the rule defers to LCM.
3. Between settlements: every other built footprint cell becomes road.
4. Ribbons: a built patch (8 neighbours) touching the footprint with at
   least ribbon_share (0.9) of its cells within ribbon_distance_m (50 m) of
   a centreline also becomes road. These are strips LCM maps beside the
   road, outside the footprint. Applied to built patches of any size, so
   the result does not depend on the minimum settlement size.

No non-built cell ever changes. Roads as barriers to surface spread are
separate: road_lines() burns one-cell lines for a (wider) selection of roads,
motorways and dual carriageways of any class (decided 2026-12-15).

Rules were chosen from analysis/roads_diagnostic.py and
analysis/roads_ribbons.py on london_se_rui_2022.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pyogrio
from rasterio import features
from scipy import ndimage

from ukrui import MASK_NODATA
from ukrui.io import Grid

# 8-neighbour (queen) structure, as for settlement patches.
_QUEEN = ndimage.generate_binary_structure(2, 2)


def read_road_links(
    roads_dir: str | Path,
    bounds: tuple[float, float, float, float],
    selection: dict[str, list[str] | None],
    pattern: str = "*_RoadLink.shp",
):
    """Road centrelines within bounds from every OS Open Roads RoadLink tile.

    Args:
        roads_dir: folder of the OS Open Roads shapefile tiles.
        bounds: (left, bottom, right, top) in the tiles' CRS (EPSG:27700).
        selection: road class -> list of formOfWay values to keep, or None
            for every formOfWay, e.g. {"Motorway": None, "A Road": [...]}.
        pattern: file name pattern of the RoadLink tiles.

    Returns:
        GeoDataFrame of the selected links, with columns class, formOfWay
        and geometry; links in tunnels are dropped (they are no part of the
        surface). Tiles outside bounds contribute nothing.
    """
    paths = sorted(Path(roads_dir).glob(pattern))
    if not paths:
        raise FileNotFoundError(f"No files matching {pattern} in {roads_dir}.")
    classes = ", ".join("'" + c.replace("'", "''") + "'" for c in selection)
    parts = [
        pyogrio.read_dataframe(path, columns=["class", "formOfWay", "structure"], bbox=bounds,
                               where=f"class IN ({classes})")
        for path in paths
    ]
    links = pd.concat([p for p in parts if len(p)] or parts[:1], ignore_index=True)
    keep = links["structure"].isna() & np.array(
        [selection[c] is None or f in selection[c] for c, f in zip(links["class"], links["formOfWay"])], dtype=bool)
    return links.loc[keep, ["class", "formOfWay", "geometry"]].reset_index(drop=True)


def road_footprint(links, grid: Grid, half_width_m: float) -> np.ndarray:
    """Boolean raster of cells whose centre lies within half_width_m of a
    road centreline."""
    if len(links) == 0:
        return np.zeros((grid.height, grid.width), bool)
    burned = features.rasterize(((g, 1) for g in links.geometry.buffer(half_width_m)),
                                out_shape=(grid.height, grid.width), transform=grid.transform,
                                fill=0, dtype=np.uint8, all_touched=False)
    return burned == 1


def centreline_distance(links, grid: Grid) -> np.ndarray:
    """Distance in metres from each cell centre to the nearest cell a road
    centreline crosses (those cells are 0), so accurate to about half a
    cell. Inf everywhere if there are no links."""
    if len(links) == 0:
        return np.full((grid.height, grid.width), np.inf)
    line = features.rasterize(((g, 1) for g in links.geometry), out_shape=(grid.height, grid.width),
                              transform=grid.transform, fill=0, dtype=np.uint8, all_touched=True)
    return ndimage.distance_transform_edt(line == 0) * grid.cell_size


def road_lines(links, grid: Grid) -> np.ndarray:
    """Boolean raster of one-cell road lines, for roads as barriers to
    surface spread (decided 2026-12-15).

    GDAL's default line burning (all_touched=False) gives 8-connected lines
    one cell wide: a diagonal stretch touches only at cell corners. Such a
    line seals only together with the corner rule (config
    block_barrier_corners), which the surface-distance path search and patch
    labelling apply. all_touched=True would give 4-connected lines that seal
    on their own, but up to two cells wide on diagonals, which is too wide
    for roads much narrower than a 25 m cell."""
    if len(links) == 0:
        return np.zeros((grid.height, grid.width), bool)
    burned = features.rasterize(((g, 1) for g in links.geometry), out_shape=(grid.height, grid.width),
                                transform=grid.transform, fill=0, dtype=np.uint8, all_touched=False)
    return burned == 1


def _disc(radius_cells: float) -> np.ndarray:
    """Boolean disc structuring element of the given radius in cells."""
    r = int(np.floor(radius_cells))
    y, x = np.ogrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= radius_cells * radius_cells


def within_settlement(
    nonroad_built: np.ndarray, road_built: np.ndarray, closing_radius_m: float, cell_size: float
) -> np.ndarray:
    """Built road cells that stay settlement (steps 2 of the module notes).

    Args:
        nonroad_built: boolean, built cells outside the road footprint.
        road_built: boolean, built cells inside the road footprint.
        closing_radius_m: radius of the closing disc.
        cell_size: cell width in metres.

    Returns:
        Boolean raster, True on road_built cells inside the closing of
        nonroad_built, or in a hole of the resulting settlement land that
        consists only of road_built cells.
    """
    radius = closing_radius_m / cell_size
    pad = int(np.ceil(radius)) + 1
    # Pad by repeating the edge cells, so the closing neither grows nor eats
    # built land at the raster edge (scipy's own border handling erodes it).
    # Runs clip to a buffered study area, so the edge lies outside it anyway.
    closed = ndimage.binary_closing(np.pad(nonroad_built, pad, mode="edge"),
                                    structure=_disc(radius))[pad:-pad, pad:-pad]
    within = road_built & closed

    settlement = nonroad_built | within
    remaining = road_built & ~within
    # Holes: groups of non-settlement cells joined by sides (the complement
    # of 8-neighbour patches) that do not reach the raster edge.
    holes = ndimage.binary_fill_holes(settlement) & ~settlement
    hole_ids, n = ndimage.label(holes)
    cells = np.bincount(hole_ids.ravel(), minlength=n + 1)
    road_cells = np.bincount(hole_ids[remaining], minlength=n + 1)
    road_only = (cells == road_cells) & (cells > 0)
    road_only[0] = False
    return within | (remaining & road_only[hole_ids])


def ribbon_cells(
    settlement: np.ndarray, footprint: np.ndarray, centre_m: np.ndarray, ribbon_distance_m: float,
    ribbon_share: float,
) -> np.ndarray:
    """Cells of built patches that are road-side ribbons (step 4).

    A patch (8 neighbours) of settlement cells is a ribbon if it touches the
    footprint (including diagonally) and at least ribbon_share of its cells
    lie within ribbon_distance_m of a centreline.
    """
    ids, n = ndimage.label(settlement, structure=_QUEEN)
    touching = np.zeros(n + 1, bool)
    touching[np.unique(ids[ndimage.binary_dilation(footprint, structure=_QUEEN)])] = True
    cells = np.bincount(ids.ravel(), minlength=n + 1)
    near = np.bincount(ids[centre_m <= ribbon_distance_m], minlength=n + 1)
    ribbon = touching & (near >= ribbon_share * cells)
    ribbon[0] = False
    return ribbon[ids]


def relabel_built(
    built_mask: np.ndarray, footprint: np.ndarray, centre_m: np.ndarray, cell_size: float,
    closing_radius_m: float, ribbon_distance_m: float, ribbon_share: float,
) -> dict[str, np.ndarray]:
    """Split LCM built land into settlement built land and road.

    Args:
        built_mask: uint8 LCM built mask (1 built, 0 other valid, 255 NoData).
        footprint: boolean road footprint (road_footprint()).
        centre_m: distance to the nearest centreline (centreline_distance()).
        cell_size: cell width in metres.
        closing_radius_m, ribbon_distance_m, ribbon_share: the rule settings
            (config roads section).

    Returns:
        {"built": uint8 mask of built land that can form settlements,
         "road": uint8 mask of built land relabelled as road}, both 1 / 0 /
        255 (NoData as in built_mask). Their 1 cells are disjoint and
        together are exactly the 1 cells of built_mask.
    """
    if not (built_mask.shape == footprint.shape == centre_m.shape):
        raise ValueError("built_mask, footprint and centre_m must share the same grid.")
    built = built_mask == 1
    road_built = built & footprint
    nonroad_built = built & ~footprint
    within = within_settlement(nonroad_built, road_built, closing_radius_m, cell_size)
    settlement = nonroad_built | within
    road = (road_built & ~within) | ribbon_cells(settlement, footprint, centre_m, ribbon_distance_m, ribbon_share)
    settlement &= ~road

    nodata = built_mask == MASK_NODATA
    out = {}
    for name, cells in (("built", settlement), ("road", road)):
        mask = cells.astype(np.uint8)
        mask[nodata] = MASK_NODATA
        out[name] = mask
    return out
