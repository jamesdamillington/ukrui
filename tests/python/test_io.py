"""Tests for src/ukrui/io.py: round trips through small GeoTIFFs in a
temporary folder. Grids are 25 m cells on British National Grid."""

import numpy as np
import pytest
import rasterio
from affine import Affine
from rasterio.crs import CRS

from ukrui.io import (
    Grid, check_metric_crs, check_same_grid, copy_style, read_band_rows, read_bands, read_grid, row_writer, write_bands,
    write_stack_vrt,
)


def bng_grid(width=3, height=2, x0=500_000, y0=200_000):
    return Grid(width, height, Affine(25, 0, x0, 0, -25, y0), CRS.from_epsg(27700))


def test_cell_area_ha_is_nominal_cell_area():
    assert bng_grid().cell_area_ha == 0.0625


def test_cell_size_is_the_cell_width_in_metres():
    assert bng_grid().cell_size == 25


@pytest.mark.parametrize("crs", [27700, "EPSG:32630", CRS.from_epsg(3035)])
def test_check_metric_crs_accepts_projected_crs_in_metres(crs):
    check_metric_crs(crs)  # British National Grid, UTM 30N, ETRS89-LAEA


@pytest.mark.parametrize("crs, units", [(4326, "degree"), (2263, "US survey foot"), (None, "no CRS")])
def test_check_metric_crs_refuses_degrees_feet_and_missing_crs(crs, units):
    with pytest.raises(ValueError, match=units):
        check_metric_crs(crs, "Raster")


def test_grid_refuses_geographic_crs_and_non_square_or_rotated_cells():
    with pytest.raises(ValueError, match="metres"):
        Grid(2, 2, Affine(0.001, 0, 0, 0, -0.001, 52), CRS.from_epsg(4326))
    with pytest.raises(ValueError, match="square"):
        Grid(2, 2, Affine(25, 0, 0, 0, -50, 100), CRS.from_epsg(27700))
    with pytest.raises(ValueError, match="square"):
        Grid(2, 2, Affine(25, 5, 0, 0, -25, 100), CRS.from_epsg(27700))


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


def test_read_band_rows_reads_a_strip_of_one_band(tmp_path):
    a = np.arange(6, dtype=np.uint8).reshape(2, 3)
    path = write_bands(tmp_path / "a.tif", {"a": a, "b": a}, bng_grid(), "uint8", 255)

    np.testing.assert_array_equal(read_band_rows(path, "a", 1, 2), a[1:2])
    with pytest.raises(KeyError, match="no band named"):
        read_band_rows(path, "c", 0, 1)
    # A single-band file needs no name; a stack does.
    single = write_bands(tmp_path / "s.tif", {"s": a}, bng_grid(), "uint8", 255)
    np.testing.assert_array_equal(read_band_rows(single, None, 0, 2), a)
    with pytest.raises(ValueError, match="name the band"):
        read_band_rows(path, None, 0, 1)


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


def test_write_bands_records_file_tags(tmp_path):
    path = write_bands(tmp_path / "t.tif", {"x": np.zeros((2, 3), dtype=np.uint8)}, bng_grid(), "uint8", 255,
                       tags={"PRODUCER": "ukrui python", "RUN": "r1"})

    with rasterio.open(path) as src:
        assert src.tags()["PRODUCER"] == "ukrui python"
        assert src.tags()["RUN"] == "r1"


def test_copy_style_gives_the_target_the_reference_style_once(tmp_path):
    (tmp_path / "masks_base.qml").write_text("<qgis>R style</qgis>")

    style = copy_style(tmp_path / "masks_base.tif", tmp_path / "masks_base_py.tif")

    assert style == tmp_path / "masks_base_py.qml"
    assert style.read_text() == "<qgis>R style</qgis>"
    # A style already there (perhaps edited in QGIS) is kept.
    style.write_text("<qgis>edited</qgis>")
    copy_style(tmp_path / "masks_base.tif", tmp_path / "masks_base_py.tif")
    assert style.read_text() == "<qgis>edited</qgis>"


def test_copy_style_returns_none_without_a_reference_style(tmp_path):
    assert copy_style(tmp_path / "a.tif", tmp_path / "a_py.tif") is None
    assert not (tmp_path / "a_py.qml").exists()


def test_write_stack_vrt_stacks_named_layers_without_copying(tmp_path):
    a = np.array([[1, 0, 255], [0, 1, 1]], dtype=np.uint8)
    b = np.array([[0, 1, 255], [1, 0, 0]], dtype=np.uint8)
    layers = {
        "veg_all": write_bands(tmp_path / "layers" / "veg_all.tif", {"veg_all": a}, bng_grid(), "uint8", 255),
        "veg_semi": write_bands(tmp_path / "layers" / "veg_semi.tif", {"veg_semi": b}, bng_grid(), "uint8", 255),
    }

    path = write_stack_vrt(tmp_path / "masks.vrt", layers, tags={"PRODUCER": "ukrui python"})
    bands, grid = read_bands(path)

    assert list(bands) == ["veg_all", "veg_semi"]
    np.testing.assert_array_equal(bands["veg_all"], a)
    np.testing.assert_array_equal(bands["veg_semi"], b)
    assert grid == bng_grid()
    with rasterio.open(path) as src:
        assert src.nodata == 255
        assert src.tags()["PRODUCER"] == "ukrui python"


def test_write_stack_vrt_keeps_working_when_its_folder_moves(tmp_path):
    layer = write_bands(tmp_path / "run" / "layers" / "x.tif", {"x": np.ones((2, 3), np.uint8)}, bng_grid(), "uint8", 255)
    write_stack_vrt(tmp_path / "run" / "stack.vrt", {"x": layer})

    (tmp_path / "run").rename(tmp_path / "moved")

    assert read_bands(tmp_path / "moved" / "stack.vrt")[0]["x"].sum() == 6


def test_write_stack_vrt_refuses_layers_that_do_not_match(tmp_path):
    mask = write_bands(tmp_path / "m.tif", {"m": np.ones((2, 3), np.uint8)}, bng_grid(), "uint8", 255)
    ids = write_bands(tmp_path / "i.tif", {"i": np.ones((2, 3), np.uint32)}, bng_grid(), "uint32", 0)
    shifted = write_bands(tmp_path / "s.tif", {"s": np.ones((2, 3), np.uint8)}, bng_grid(x0=500_025), "uint8", 255)
    two = write_bands(tmp_path / "two.tif", {"a": np.ones((2, 3), np.uint8), "b": np.ones((2, 3), np.uint8)},
                      bng_grid(), "uint8", 255)

    with pytest.raises(ValueError, match="data type or NoData"):
        write_stack_vrt(tmp_path / "x.vrt", {"m": mask, "i": ids})
    with pytest.raises(ValueError, match="different grids"):
        write_stack_vrt(tmp_path / "x.vrt", {"m": mask, "s": shifted})
    with pytest.raises(ValueError, match="single-band"):
        write_stack_vrt(tmp_path / "x.vrt", {"two": two})


def test_row_writer_writes_pieces_starting_on_tile_rows(tmp_path):
    grid = bng_grid(width=3, height=600)
    path = tmp_path / "codes.tif"
    with row_writer(path, grid, "uint32", 0, "codes", tags={"run": "test"}) as write:
        write(0, np.full((256, 3), 7, np.uint32))    # rows 0-255
        write(512, np.full((88, 3), 9, np.uint32))   # rows 512-599; rows 256-511 never written
    bands, read = read_bands(path)
    codes = bands["codes"]  # band named as given
    assert read == grid
    assert (codes[:256] == 7).all() and (codes[512:] == 9).all()
    assert (codes[256:512] == 0).all()  # unwritten rows read as NoData (0)
    with rasterio.open(path) as src:
        assert (src.dtypes[0], src.nodata, src.block_shapes[0]) == ("uint32", 0, (256, 256))
        assert src.tags()["run"] == "test"


def test_row_writer_refuses_pieces_off_tile_rows_or_off_the_grid(tmp_path):
    grid = bng_grid(width=3, height=600)
    with row_writer(tmp_path / "c.tif", grid, "uint32", 0, "codes") as write:
        with pytest.raises(ValueError, match="tile row"):
            write(100, np.zeros((10, 3), np.uint32))   # starts part-way through a tile row
        with pytest.raises(ValueError, match="does not fit"):
            write(0, np.zeros((10, 4), np.uint32))     # 4 columns on a 3-column grid
        with pytest.raises(ValueError, match="does not fit"):
            write(512, np.zeros((100, 3), np.uint32))  # rows 512-611 run past row 599
