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
    level codes uint32,  NoData 0    (ukrui.levels.level_codes; row_writer)
"""

import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyproj
import rasterio
import rasterio.windows
from affine import Affine
from rasterio.crs import CRS

BLOCK_SIZE = 256  # internal tile size (rows and columns) of every GeoTIFF written here


def check_metric_crs(crs, what: str = "data") -> None:
    """Raise ValueError unless crs is projected with metres on both axes.

    Distances, buffers, focal radii and areas are all in metres, and are
    computed from coordinates or cell sizes, so data in degrees or feet
    would give wrong numbers silently. British National Grid passes; other
    land cover products may need reprojecting first (left to the caller,
    as resampling class rasters is a decision).

    Args:
        crs: anything pyproj reads: rasterio or pyproj CRS, EPSG code, WKT.
        what: name of the data, for the error message.
    """
    if crs is None:
        raise ValueError(f"{what} has no CRS; a projected CRS in metres is needed.")
    crs = pyproj.CRS.from_user_input(crs)
    units = {axis.unit_name for axis in crs.axis_info}
    if not crs.is_projected or not units <= {"metre", "meter"}:
        raise ValueError(f"{what} is in {crs.name} ({', '.join(sorted(units))}); a projected CRS in metres is needed.")


@dataclass(frozen=True)
class Grid:
    """Where a raster's cells are: size, position and CRS.

    Checked on creation: the CRS must be projected in metres and cells
    square and unrotated, as every distance, window and area assumes.
    """

    width: int
    height: int
    transform: Affine
    crs: CRS

    def __post_init__(self):
        check_metric_crs(self.crs, "Raster")
        t = self.transform
        if t.b != 0 or t.d != 0 or t.a <= 0 or t.e != -t.a:
            raise ValueError(f"Raster cells must be square and north-up; transform is {tuple(t)[:6]}.")

    @property
    def cell_size(self) -> float:
        """Cell width (= height) in metres, e.g. 25 for the LCM."""
        return self.transform.a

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


def read_band_rows(path: str | Path, name: str | None, row_start: int, row_stop: int) -> np.ndarray:
    """Rows row_start to row_stop (exclusive) of one named band, for
    processing a large raster in strips. name None reads a single-band file."""
    with rasterio.open(path) as src:
        descriptions = list(src.descriptions)
        if name is None:
            if src.count != 1:
                raise ValueError(f"{path} has {src.count} bands; name the band to read.")
            index = 1
        elif name in descriptions:
            index = descriptions.index(name) + 1
        else:
            raise KeyError(f"{path} has no band named {name}; bands are {descriptions}")
        window = rasterio.windows.Window(0, row_start, src.width, row_stop - row_start)
        return src.read(index, window=window)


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
    tags: dict[str, str] | None = None,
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
        tags: file-level metadata, e.g. provenance (ukrui.outputs); QGIS
            shows it under Layer Properties > Information.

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
        "blockxsize": BLOCK_SIZE,
        "blockysize": BLOCK_SIZE,
        "compress": "deflate",
    }
    with rasterio.open(path, "w", **profile) as dst:
        for index, (name, array) in enumerate(bands.items(), start=1):
            # Cast per band rather than all at once, so only one converted
            # band is held in memory (e.g. int32 ids written as uint32).
            dst.write(array.astype(dtype, copy=False), index)
            dst.set_band_description(index, name)
        if tags:
            dst.update_tags(**tags)
    return path


@contextmanager
def row_writer(path: str | Path, grid: Grid, dtype: str, nodata: float | None, band_name: str,
               tags: dict[str, str] | None = None):
    """Write a single-band raster in horizontal pieces, for layers built in
    strips that are never held whole in memory (e.g. level codes).

    The file is laid out as write_bands() lays it out (256 x 256 tiles,
    DEFLATE). Each piece must start on a tile row (a multiple of 256 rows),
    so every tile is written once, whole: a piece ending part-way through a
    tile row would leave tiles that GDAL has to re-read and recompress when
    the next piece fills them.

    Usage:
        with row_writer(path, grid, "uint32", 0, "codes") as write:
            write(row_start, rows)   # rows: 2D array, grid.width columns

    Yields:
        write(row_start, rows), to be called with pieces in any order that
        together cover the rows wanted; rows never written read as nodata.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    profile = {
        "driver": "GTiff", "width": grid.width, "height": grid.height, "count": 1, "dtype": dtype,
        "nodata": nodata, "crs": grid.crs, "transform": grid.transform, "tiled": True,
        "blockxsize": BLOCK_SIZE, "blockysize": BLOCK_SIZE, "compress": "deflate",
    }
    with rasterio.open(path, "w", **profile) as dst:
        def write(row_start: int, rows: np.ndarray) -> None:
            if row_start % BLOCK_SIZE:
                raise ValueError(f"A piece must start on a tile row (a multiple of {BLOCK_SIZE}); got {row_start}.")
            if rows.ndim != 2 or rows.shape[1] != grid.width or row_start + rows.shape[0] > grid.height:
                raise ValueError(f"Piece of shape {rows.shape} at row {row_start} does not fit the grid.")
            window = rasterio.windows.Window(0, row_start, grid.width, rows.shape[0])
            dst.write(rows.astype(dtype, copy=False), 1, window=window)

        dst.set_band_description(1, band_name)
        yield write
        if tags:
            dst.update_tags(**tags)


def copy_style(reference: str | Path, target: str | Path) -> Path | None:
    """Copy the QGIS style beside a reference raster to sit beside target.

    QGIS applies a .qml with the same name as a raster when it loads it, so
    copying a style (qgis/masks_base.qml -> <run>/masks_base.qml) opens the
    output styled. An existing target style is kept, as it may have been
    edited in QGIS.

    Returns:
        The target style path, or None if the reference has no style.
    """
    source = Path(reference).with_suffix(".qml")
    destination = Path(target).with_suffix(".qml")
    if not source.exists():
        return None
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    return destination


def read_zones(path: str | Path, id_field: str, id_name: str | None = None):
    """Read zone polygons (e.g. LSOAs), keeping only the id and geometry.

    Args:
        path: vector file.
        id_field: zone identifier in the file (e.g. CODE).
        id_name: name to give the identifier in all outputs (e.g. LSOA21CD);
            defaults to id_field.

    Returns:
        GeoDataFrame with the id column and valid geometries. The London LSOA
        file has at least one invalid geometry, which can break zonal
        extraction; make_valid() leaves valid geometries unchanged.
    """
    import geopandas as gpd  # imported here so raster-only use needs no vector stack

    zones = gpd.read_file(path)
    if id_field not in zones.columns:
        raise KeyError(f"Field '{id_field}' not found in {path}.")
    ids = zones[id_field]
    if ids.isna().any() or ids.duplicated().any():
        raise ValueError(f"Zone id field '{id_field}' has missing or duplicate values.")
    id_name = id_name or id_field
    zones = zones[[id_field, "geometry"]].rename(columns={id_field: id_name})
    return zones.set_geometry(zones.geometry.make_valid())


# GDAL names of the numpy data types the pipeline writes.
_GDAL_TYPES = {"uint8": "Byte", "uint16": "UInt16", "int16": "Int16", "uint32": "UInt32",
               "int32": "Int32", "float32": "Float32", "float64": "Float64"}


def write_stack_vrt(path: str | Path, layers: dict[str, str | Path], tags: dict[str, str] | None = None) -> Path:
    """Stack single-band rasters into one multi-band VRT, without copying cells.

    The pipeline writes each layer to its own file (one Snakemake rule per
    layer); the VRT gives the stack R's file name and band names, so QGIS,
    the comparison with R and R itself open it like R's multi-band GeoTIFF.
    Sources are referenced relative to the VRT, so the folder can be moved.

    Args:
        path: the .vrt to write.
        layers: band name -> single-band file, in band order. All must share
            grid, data type and NoData value.
        tags: file-level metadata, as in write_bands().
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    grids, kinds = [], set()
    for name, source in layers.items():
        with rasterio.open(source) as src:
            if src.count != 1:
                raise ValueError(f"{source} has {src.count} bands; stack single-band files only.")
            grids.append(Grid(src.width, src.height, src.transform, src.crs))
            kinds.add((src.dtypes[0], src.nodata))
    grid = check_same_grid(*grids)
    if len(kinds) != 1:
        raise ValueError(f"Layers differ in data type or NoData value: {sorted(kinds, key=str)}")
    dtype, nodata = kinds.pop()

    def escape(text):
        return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

    lines = [f'<VRTDataset rasterXSize="{grid.width}" rasterYSize="{grid.height}">',
             f"  <SRS>{escape(grid.crs.to_wkt())}</SRS>",
             f"  <GeoTransform>{', '.join(repr(v) for v in grid.transform.to_gdal())}</GeoTransform>"]
    if tags:
        lines += ["  <Metadata>"] + [f'    <MDI key="{escape(k)}">{escape(v)}</MDI>' for k, v in tags.items()]
        lines += ["  </Metadata>"]
    for index, (name, source) in enumerate(layers.items(), start=1):
        relative = Path(source).resolve().relative_to(path.parent.resolve(), walk_up=True)
        lines += [f'  <VRTRasterBand dataType="{_GDAL_TYPES[dtype]}" band="{index}">',
                  f"    <Description>{escape(name)}</Description>"]
        if nodata is not None:
            lines.append(f"    <NoDataValue>{nodata!r}</NoDataValue>")
        lines += ["    <SimpleSource>",
                  f'      <SourceFilename relativeToVRT="1">{escape(relative.as_posix())}</SourceFilename>',
                  "      <SourceBand>1</SourceBand>",
                  "    </SimpleSource>",
                  "  </VRTRasterBand>"]
    lines.append("</VRTDataset>")
    path.write_text("\n".join(lines) + "\n")
    return path


def write_vector_layers(path: str | Path, layers: dict) -> Path:
    """Write GeoDataFrames as named layers of one GeoPackage, replacing the
    file, e.g. the study area and its buffer."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    for name, frame in layers.items():
        frame.to_file(path, layer=name, driver="GPKG")
    return path
