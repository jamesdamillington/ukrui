"""Study areas, clipping and zone selection. Port of R/clip.R.

Design (decided 2026-12-13, see docs/wiki "RUI definition", "Study-area edge
effects", and "Data"):
- The study area is the union of a set of boundary polygons, e.g. London
  plus its bordering fire and rescue service (FRS) areas, or all English FRS
  areas for England.
- Rasters are classified on the study area plus a 5 km buffer, so distances
  and patches near the edge of the core area are not truncated. The buffer
  is a polygon buffer of the study area, and cells outside it are masked
  (NoData), rather than cropping to a bounding box.
- Zones (LSOAs) are selected for the core study area, not the buffer.
"""

import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.windows import Window

from ukrui.io import Grid, check_metric_crs

# Bands of the UKCEH LCM 25 m product, as R's read_lcm() names them: class
# code, per-parcel probability (0-100) and parcel purity (0-100).
LCM_BAND_NAMES = ["class", "probability", "purity"]

# Segments per quarter circle in buffers: sf::st_buffer's default
# (nQuadSegs = 30), so buffered outlines, and the cells they keep, match R's.
BUFFER_QUAD_SEGS = 30


def study_area(boundaries: gpd.GeoDataFrame, name: str = "study_area") -> gpd.GeoDataFrame:
    """Dissolve boundary polygons into one study-area polygon.

    Geometries are made valid first, because boundary files can hold invalid
    rings that make the union fail or leave slivers. Attributes are dropped.

    Returns a one-row GeoDataFrame with a `name` column.
    """
    geometry = boundaries.geometry.make_valid().union_all()
    return gpd.GeoDataFrame({"name": [name]}, geometry=[geometry], crs=boundaries.crs)


def buffer_study_area(area: gpd.GeoDataFrame, buffer_m: float) -> gpd.GeoDataFrame:
    """Buffer a study area outwards by buffer_m metres.

    The area must be in a projected CRS in metres, or buffer_m would mean
    something else.
    """
    check_metric_crs(area.crs, "Study area")
    if buffer_m < 0:
        raise ValueError("buffer_m must be zero or positive.")
    return area.assign(geometry=area.buffer(buffer_m, quad_segs=BUFFER_QUAD_SEGS))


def clip_raster(
    path: str | Path, area: gpd.GeoDataFrame, band_names: list[str] | None = None
) -> tuple[dict[str, np.ndarray], Grid]:
    """Clip a raster file to a polygon: crop to the polygon's extent, then set
    cells outside it to the file's NoData value.

    The crop snaps outwards to the raster's own cell grid, so the result is
    aligned with the source (a GB LCM clip shares the GB grid) and never
    resampled. A cell is kept if the polygon touches it, as terra::mask()
    does by default (touches = TRUE), so the clip reaches up to one cell
    beyond the polygon edge: immaterial at the edge of a 5 km buffer, and it
    reproduces R's clips exactly. Every band is clipped.

    band_names names the bands, e.g. LCM_BAND_NAMES for the UKCEH source,
    whose bands are unnamed; None keeps the file's band descriptions.

    Returns (bands, grid) as ukrui.io.read_bands() does.
    """
    with rasterio.open(path) as src:
        if area.crs != src.crs:
            raise ValueError("Raster and area have different CRS; transform the area first.")
        if src.nodata is None:
            raise ValueError(f"{path} has no NoData value to mark cells outside the area.")

        # Window in fractional rows and columns, snapped outwards to whole
        # cells and limited to the raster.
        xmin, ymin, xmax, ymax = area.total_bounds
        inverse = ~src.transform
        col0, row0 = inverse @ (xmin, ymax)
        col1, row1 = inverse @ (xmax, ymin)
        col0, row0 = max(math.floor(col0), 0), max(math.floor(row0), 0)
        col1, row1 = min(math.ceil(col1), src.width), min(math.ceil(row1), src.height)
        window = Window(col0, row0, col1 - col0, row1 - row0)

        data = src.read(window=window)
        transform = src.window_transform(window)
        grid = Grid(window.width, window.height, transform, src.crs)
        outside = geometry_mask(area.geometry, out_shape=(grid.height, grid.width), transform=transform, all_touched=True)
        data[:, outside] = src.nodata
        names = list(band_names) if band_names is not None else list(src.descriptions)
        if len(names) != src.count or None in names:
            raise ValueError(f"{path} has {src.count} bands; give a name for each (band_names).")
    return dict(zip(names, data)), grid


def select_zones(zones: gpd.GeoDataFrame, area: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Select the zones whose point on surface lies inside the area.

    A point on surface is always inside its polygon, unlike a centroid. Each
    zone thus belongs to exactly one area, and zones whose edges differ
    slightly from the area's boundary (different generalisation or source,
    coastline clipping) are neither lost nor picked up as slivers.
    Uncertain: a zone straddling the area's edge is assigned by one point; if
    edge zones matter, compare with an area-share rule.

    Returns the selected rows of zones, unchanged.
    """
    if zones.crs != area.crs:
        raise ValueError("Zones and area have different CRS; transform one first.")
    points = zones.geometry.representative_point()
    inside = points.intersects(area.geometry.union_all())
    return zones[inside.to_numpy()]
