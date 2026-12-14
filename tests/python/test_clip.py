"""Tests for src/ukrui/clip.py and read_zones() in src/ukrui/io.py,
mirroring tests/testthat/test-clip.R and the read_zones tests in test-io.R.
Synthetic squares and 25 m rasters on British National Grid."""

import geopandas as gpd
import numpy as np
import pytest
from affine import Affine
from rasterio.crs import CRS
from shapely.geometry import Polygon, box

from ukrui.clip import buffer_study_area, clip_raster, select_zones, study_area
from ukrui.io import Grid, read_zones, write_bands


def squares(*boxes, crs=27700, **columns):
    return gpd.GeoDataFrame(columns, geometry=[box(*b) for b in boxes], crs=crs)


def write_raster(path, bands):
    """Write 4x4 bands of 25 m cells, x and y from 0 to 100, NoData 0."""
    grid = Grid(4, 4, Affine(25, 0, 0, 0, -25, 100), CRS.from_epsg(27700))
    return write_bands(path, bands, grid, "uint8", 0)


BY_ROW = np.arange(1, 17, dtype=np.uint8).reshape(4, 4)  # values 1-16 by row


def test_study_area_dissolves_touching_polygons_into_one():
    area = study_area(squares((0, 0, 100, 100), (100, 0, 200, 100), id=["a", "b"]), name="test")

    assert len(area) == 1
    assert area["name"].iloc[0] == "test"
    assert area.area.iloc[0] == 200 * 100


def test_buffer_study_area_grows_the_area_by_the_buffer_distance():
    area = squares((0, 0, 100, 100), name=["a"])

    buffered = buffer_study_area(area, 10)

    np.testing.assert_allclose(buffered.total_bounds, [-10, -10, 110, 110])
    assert buffer_study_area(area, 0).area.iloc[0] == area.area.iloc[0]


def test_buffer_study_area_refuses_longitude_latitude_and_negative_buffers():
    with pytest.raises(ValueError, match="projected CRS"):
        buffer_study_area(squares((0, 0, 1, 1), crs=4326, name=["a"]), 10)
    with pytest.raises(ValueError, match="zero or positive"):
        buffer_study_area(squares((0, 0, 100, 100), name=["a"]), -1)


def test_clip_raster_masks_cells_outside_the_area_on_the_source_grid(tmp_path):
    path = write_raster(tmp_path / "r.tif", {"class": BY_ROW})
    # L-shape: the bottom half plus the top-left quarter. Its bounding box is
    # the whole raster, so only the mask removes the top-right quarter.
    l_shape = study_area(squares((0, 0, 100, 50), (0, 50, 50, 100), id=[1, 2]))

    bands, grid = clip_raster(path, l_shape)

    assert (grid.width, grid.height) == (4, 4)
    assert grid.transform == Affine(25, 0, 0, 0, -25, 100)
    np.testing.assert_array_equal(bands["class"], [
        [1, 2, 0, 0],
        [5, 6, 0, 0],
        [9, 10, 11, 12],
        [13, 14, 15, 16],
    ])


def test_clip_raster_crops_to_a_smaller_area_and_keeps_every_band(tmp_path):
    path = write_raster(tmp_path / "r.tif", {"class": BY_ROW, "probability": BY_ROW + 100})
    # Square over the two middle columns of the top two rows, not on cell
    # edges: the crop snaps outwards to whole cells.
    area = squares((30, 55, 70, 95), name=["a"])

    bands, grid = clip_raster(path, area)

    assert list(bands) == ["class", "probability"]
    assert grid.transform == Affine(25, 0, 25, 0, -25, 100)
    assert (grid.width, grid.height) == (2, 2)
    np.testing.assert_array_equal(bands["class"], [[2, 3], [6, 7]])
    np.testing.assert_array_equal(bands["probability"], [[102, 103], [106, 107]])


def test_clip_raster_keeps_every_cell_the_area_touches(tmp_path):
    path = write_raster(tmp_path / "r.tif", {"class": BY_ROW})
    # Triangle over the top-left corner, above the line y = x + 20. Cells the
    # line crosses are kept even where their centre is outside, as
    # terra::mask() does: in row 1 (y 50-75) the line runs from x = 30 to 55,
    # so column 2 (x 50-75) is kept though its centre (62.5, 62.5) is not.
    triangle = gpd.GeoDataFrame(geometry=[Polygon([(0, 100), (80, 100), (0, 20)])], crs=27700)

    bands, _ = clip_raster(path, triangle)

    np.testing.assert_array_equal(
        bands["class"], [[1, 2, 3, 4], [5, 6, 7, 0], [9, 10, 0, 0], [13, 0, 0, 0]]
    )


def test_clip_raster_names_unnamed_bands_and_checks_the_count(tmp_path):
    path = write_raster(tmp_path / "r.tif", {"class": BY_ROW})
    area = squares((0, 0, 100, 100), name=["a"])

    bands, _ = clip_raster(path, area, band_names=["lcm_class"])

    assert list(bands) == ["lcm_class"]
    with pytest.raises(ValueError, match="give a name for each"):
        clip_raster(path, area, band_names=["a", "b"])


def test_clip_raster_refuses_an_area_in_another_crs(tmp_path):
    path = write_raster(tmp_path / "r.tif", {"class": BY_ROW})

    with pytest.raises(ValueError, match="different CRS"):
        clip_raster(path, squares((0, 0, 1, 1), crs=4326, name=["a"]))


def test_select_zones_takes_zones_whose_surface_point_is_inside_the_area():
    zones = squares((0, 0, 100, 100), (100, 0, 200, 100), (300, 0, 400, 100), code=["inside", "sliver", "outside"])
    # The area covers the first zone and overlaps the second by 5 m only, as
    # boundaries from different sources would.
    area = squares((-1, -1, 105, 101), name=["a"])

    selected = select_zones(zones, area)

    assert selected["code"].tolist() == ["inside"]
    assert list(selected.columns) == list(zones.columns)


def test_select_zones_refuses_zones_in_another_crs():
    with pytest.raises(ValueError, match="different CRS"):
        select_zones(squares((0, 0, 1, 1), crs=4326, code=["a"]), squares((0, 0, 100, 100), name=["a"]))


# ---- read_zones ----------------------------------------------------------------


def test_read_zones_keeps_only_the_id_renamed_and_geometry(tmp_path):
    path = tmp_path / "zones.gpkg"
    squares((0, 0, 1, 1), (1, 0, 2, 1), CODE=["a", "b"], other=[1, 2]).to_file(path)

    zones = read_zones(path, "CODE", id_name="LSOA21CD")

    assert list(zones.columns) == ["LSOA21CD", "geometry"]
    assert zones["LSOA21CD"].tolist() == ["a", "b"]


def test_read_zones_errors_on_a_missing_or_duplicate_id(tmp_path):
    path = tmp_path / "zones.gpkg"
    squares((0, 0, 1, 1), (1, 0, 2, 1), CODE=["a", "a"]).to_file(path)

    with pytest.raises(KeyError, match="not found"):
        read_zones(path, "MISSING")
    with pytest.raises(ValueError, match="duplicate"):
        read_zones(path, "CODE")


def test_read_zones_repairs_invalid_geometries(tmp_path):
    path = tmp_path / "zones.gpkg"
    bowtie = Polygon([(0, 0), (1, 1), (1, 0), (0, 1), (0, 0)])
    gpd.GeoDataFrame({"CODE": ["a"]}, geometry=[bowtie], crs=27700).to_file(path)

    zones = read_zones(path, "CODE")

    assert zones.is_valid.all()
