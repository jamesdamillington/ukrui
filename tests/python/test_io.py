"""Tests for src/ukrui/io.py: round trips through small GeoTIFFs in a
temporary folder. Grids are 25 m cells on British National Grid."""

import numpy as np
import pytest
import rasterio
from affine import Affine
from rasterio.crs import CRS

from ukrui.io import Grid, check_same_grid, read_bands, read_grid, write_bands


def bng_grid(width=3, height=2, x0=500_000, y0=200_000):
    return Grid(width, height, Affine(25, 0, x0, 0, -25, y0), CRS.from_epsg(27700))


def test_cell_area_ha_is_nominal_cell_area():
    assert bng_grid().cell_area_ha == 0.0625


def test_write_bands_round_trips_masks_with_names_and_nodata(tmp_path):
    grid = bng_grid()
    veg = np.array([[1, 0, 255], [0, 1, 1]], dtype=np.uint8)
    built = np.array([[0, 1, 255], [1, 0, 0]], dtype=np.uint8)

    path = write_bands(tmp_path / "sub" / "masks.tif", {"veg": veg, "built": built}, grid, "uint8", 255)
    bands, read_back = read_bands(path)

    assert list(bands) == ["veg", "built"]
    np.testing.assert_array_equal(bands["veg"], veg)
    assert read_back == grid
    with rasterio.open(path) as src:
        assert src.nodata == 255
        assert src.profile["tiled"]
        assert src.block_shapes[0] == (256, 256)
        assert src.compression.value == "DEFLATE"


def test_write_bands_writes_int32_ids_as_uint32_with_zero_nodata(tmp_path):
    ids = np.array([[1, 0, 2], [0, 0, 2]], dtype=np.int32)

    path = write_bands(tmp_path / "ids.tif", {"veg_all": ids}, bng_grid(), "uint32", 0)
    bands, _ = read_bands(path)

    assert bands["veg_all"].dtype == np.uint32
    np.testing.assert_array_equal(bands["veg_all"], ids)


def test_write_bands_keeps_nan_and_inf_in_float_layers(tmp_path):
    values = np.array([[0.5, np.nan, np.inf], [1.0, 2.0, np.nan]], dtype=np.float32)

    path = write_bands(tmp_path / "area.tif", {"area": values}, bng_grid(), "float32", None)
    bands, _ = read_bands(path)

    np.testing.assert_array_equal(bands["area"], values)


def test_read_bands_reads_named_bands_in_the_order_asked(tmp_path):
    a = np.zeros((2, 3), dtype=np.uint8)
    b = np.ones((2, 3), dtype=np.uint8)
    path = write_bands(tmp_path / "ab.tif", {"a": a, "b": b}, bng_grid(), "uint8", 255)

    bands, _ = read_bands(path, ["b"])

    assert list(bands) == ["b"]
    np.testing.assert_array_equal(bands["b"], b)
    with pytest.raises(KeyError, match="no band named"):
        read_bands(path, ["c"])


def test_write_bands_rejects_arrays_off_the_grid(tmp_path):
    with pytest.raises(ValueError, match="do not match the grid"):
        write_bands(tmp_path / "x.tif", {"x": np.zeros((3, 3), dtype=np.uint8)}, bng_grid(), "uint8", 255)


def test_check_same_grid_rejects_shifted_grids(tmp_path):
    path = write_bands(tmp_path / "g.tif", {"x": np.zeros((2, 3), dtype=np.uint8)}, bng_grid(), "uint8", 255)

    assert check_same_grid(read_grid(path), bng_grid()) == bng_grid()
    with pytest.raises(ValueError, match="different grids"):
        check_same_grid(bng_grid(), bng_grid(x0=500_025))
