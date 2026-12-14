"""Raster stage of the UK rural-urban interface (RUI) pipeline.

Replaced the R raster code on 2026-12-14 (last in git tag r-raster-final),
after reproducing its outputs. Analytical functions take and return arrays
and never write files; ukrui.io and ukrui.pipeline do the file work.

Conventions shared by the modules (same meanings as the R code, different
encodings because numpy arrays have no NA for integers):
    - Masks are uint8: 1 = cell in the set, 0 = other valid cell,
      MASK_NODATA (255) = NoData.
    - Patch ids are int32: 1..n on patch cells, 0 on every other cell
      (NoData included), where R uses NA.
    - Patch attributes (e.g. area) are float32, NaN off patch cells.
"""

MASK_NODATA = 255


def _set_proj_data() -> None:
    """Point PROJ_DATA at pyproj's PROJ data if it is unset.

    `conda activate` sets PROJ_DATA, but Snakemake and its jobs may run the
    environment's Python without activating it. GDAL as used by pyogrio then
    cannot open PROJ's database and prints "proj_create_from_database: Open
    of .../share/proj failed". Outputs were unaffected (CRS definitions
    complete, checked 2026-12-14), but the noise would hide a real PROJ
    error. rasterio and pyproj find the data on their own. Runs on import,
    before any GDAL call, and child processes inherit it.
    """
    import os

    if not os.environ.get("PROJ_DATA"):
        from pyproj.datadir import get_data_dir

        os.environ["PROJ_DATA"] = get_data_dir()


_set_proj_data()
