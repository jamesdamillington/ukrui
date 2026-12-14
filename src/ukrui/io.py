"""Reading and writing rasters. The only module that touches files.

Analytical functions elsewhere take and return arrays. Rasters here are
dicts of named 2D arrays (one per band, named by the band description, as R
keeps layer names) plus a Grid describing where they sit.

Files are written as R's write_tiled_raster() writes them, so the R analysis
and QGIS read Python outputs unchanged: 256 x 256 internal tiles, DEFLATE
compression, band names as band descriptions. Codings (as in R):
    masks       uint8,   NoData 255  (MASK_NODATA)
    patch ids   uint32,  NoData 0
    attributes  float32, no NoData value: NaN off patches or on NoData
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine
from rasterio.crs import CRS


@dataclass(frozen=True)
class Grid:
    """Where a raster's cells are: size, position and CRS."""

    width: int
    height: int
    transform: Affine
    crs: CRS

    @property
    def cell_area_ha(self) -> float:
        """Nominal cell area in hectares (CRS units in metres), e.g. 0.0625
        for 25 m cells. Nominal, not ellipsoidal, as in R (decided 2026-12-08)."""
        return abs(self.transform.a * self.transform.e) / 10_000


def read_bands(path: str | Path, names: list[str] | None = None) -> tuple[dict[str, np.ndarray], Grid]:
    """Read bands of a raster by name.

    Args:
        path: raster file whose bands carry names (band descriptions).
        names: bands to read; None reads all, in file order.

    Returns:
        (bands, grid): name -> 2D array in the file's data type, and the grid.
        NoData cells keep the file's NoData value (e.g. 255 in masks).
    """
    with rasterio.open(path) as src:
        descriptions = list(src.descriptions)
        if names is None:
            names = descriptions
        missing = [name for name in names if name not in descriptions]
        if missing:
            raise KeyError(f"{path} has no band named {missing}; bands are {descriptions}")
        bands = {name: src.read(descriptions.index(name) + 1) for name in names}
        grid = Grid(src.width, src.height, src.transform, src.crs)
    return bands, grid


def read_grid(path: str | Path) -> Grid:
    """The grid of a raster file, without reading its cells."""
    with rasterio.open(path) as src:
        return Grid(src.width, src.height, src.transform, src.crs)


def check_same_grid(*grids: Grid) -> Grid:
    """Raise ValueError unless all grids are the same; return the first."""
    first = grids[0]
    for grid in grids[1:]:
        if grid != first:
            raise ValueError(f"Rasters are on different grids: {first} and {grid}")
    return first


def write_bands(
    path: str | Path,
    bands: dict[str, np.ndarray],
    grid: Grid,
    dtype: str,
    nodata: float | None,
) -> Path:
    """Write named bands as one tiled, compressed GeoTIFF.

    Args:
        path: file to write; its folder is created if needed.
        bands: name -> 2D array on grid; written in dict order.
        grid: the arrays' grid.
        dtype: file data type, e.g. "uint8" (masks), "uint32" (patch ids),
            "float32" (distances, areas, shares).
        nodata: NoData value to record, e.g. 255 for masks, 0 for patch ids;
            None for float layers, where NaN marks missing cells.

    Returns:
        The path written, so a pipeline can track it as a file output.
    """
    shapes = {array.shape for array in bands.values()}
    if shapes != {(grid.height, grid.width)}:
        raise ValueError(f"Band shapes {shapes} do not match the grid ({grid.height}, {grid.width})")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    profile = {
        "driver": "GTiff",
        "width": grid.width,
        "height": grid.height,
        "count": len(bands),
        "dtype": dtype,
        "nodata": nodata,
        "crs": grid.crs,
        "transform": grid.transform,
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
        "compress": "deflate",
    }
    with rasterio.open(path, "w", **profile) as dst:
        for index, (name, array) in enumerate(bands.items(), start=1):
            # Cast per band rather than all at once, so only one converted
            # band is held in memory (e.g. int32 ids written as uint32).
            dst.write(array.astype(dtype, copy=False), index)
            dst.set_band_description(index, name)
    return path
