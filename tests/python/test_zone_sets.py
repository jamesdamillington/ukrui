"""Tests for ukrui.zone_sets: BNG grid references and squares clipped to a
study area, on small synthetic areas."""

import geopandas as gpd
import pytest
from shapely.geometry import Polygon, box

from affine import Affine
from rasterio.crs import CRS

from ukrui.io import Grid
from ukrui.zone_sets import bng_reference, bng_squares, check_squares_hold_whole_cells, whole_squares


def area(geometry, crs=27700):
    return gpd.GeoDataFrame({"name": ["study_area"]}, geometry=[geometry], crs=crs)


# ---- grid references ---------------------------------------------------------------


@pytest.mark.parametrize("easting, northing, size_m, expected", [
    (0, 0, 100_000, "SV"),                 # south-west corner of the grid (Scilly)
    (400_000, 100_000, 100_000, "SU"),     # second letter U: fifth column, fourth row of the S block
    (300_000, 500_000, 100_000, "NY"),     # Lake District
    (400_000, 1_200_000, 100_000, "HP"),   # Shetland: letter H is not shifted (I is skipped only after H)
    (530_000, 180_000, 10_000, "TQ38"),    # one digit pair: 30 km east, 80 km north within TQ, in 10 km
    (530_000, 180_000, 1_000, "TQ3080"),   # central London; two digits per axis in km
    (530_000, 179_000, 1_000, "TQ3079"),   # the square to its south
    (530_100, 180_200, 100, "TQ301802"),   # three digits per axis in 100 m
])
def test_bng_reference_of_power_of_ten_squares(easting, northing, size_m, expected):
    assert bng_reference(easting, northing, size_m) == expected


@pytest.mark.parametrize("easting, northing, size_m, expected", [
    (530_000, 180_000, 500, "TQ3080SW"),   # corner of the 1 km square: its south-west quadrant
    (530_500, 180_000, 500, "TQ3080SE"),   # 500 m east
    (530_000, 180_500, 500, "TQ3080NW"),   # 500 m north
    (530_500, 180_500, 500, "TQ3080NE"),   # both
    (535_000, 180_000, 5_000, "TQ38SE"),   # OS's 5 km quadrant of a 10 km square
])
def test_bng_reference_of_half_sizes_adds_the_quadrant(easting, northing, size_m, expected):
    assert bng_reference(easting, northing, size_m) == expected


def test_bng_reference_refuses_corners_off_the_lattice_outside_the_grid_or_odd_sizes():
    with pytest.raises(ValueError, match="lattice"):
        bng_reference(530_250, 180_000, 500)  # 250 m is not a multiple of 500 m
    with pytest.raises(ValueError, match="outside"):
        bng_reference(700_000, 0, 1_000)  # the grid ends at 700 km east
    with pytest.raises(ValueError, match="power of ten"):
        bng_reference(530_000, 180_000, 250)  # 250 m is neither a power of ten nor half of one


# ---- squares ---------------------------------------------------------------------------


def test_squares_cover_the_area_and_are_clipped_to_it():
    # A 2.5 x 1.5 km rectangle from (100, 200) km: 1 km squares in three
    # columns and two rows, the last column and row cut in half.
    zones = bng_squares(area(box(100_000, 200_000, 102_500, 201_500)), 1_000, block_m=2_000)
    got = {(r.easting, r.northing): round(r.area_ha, 6) for r in zones.itertuples()}
    assert got == {
        (100_000, 200_000): 100, (101_000, 200_000): 100,  # whole squares
        (102_000, 200_000): 50,                            # half width
        (100_000, 201_000): 50, (101_000, 201_000): 50,    # half height
        (102_000, 201_000): 25,                            # half of each
    }
    assert zones["area_ha"].sum() == pytest.approx(375)  # 2.5 x 1.5 km = 3.75 km2
    assert (zones["square_area_ha"] == 100).all()  # 1 km2 = 100 ha, clipped or not
    assert zones["bng_ref"].iloc[0] == "SM0000"  # (100, 200) km: the south-west corner of SM (Pembrokeshire)


def test_squares_inside_whole_blocks_are_kept_whole():
    # A 4 km square on the lattice: four 2 km blocks, all inside.
    zones = bng_squares(area(box(100_000, 200_000, 104_000, 204_000)), 1_000, block_m=2_000)
    assert len(zones) == 16  # 4 x 4 squares
    assert (zones["area_ha"] == 100).all()  # none clipped
    assert zones["bng_ref"].is_unique


def test_squares_that_only_touch_the_area_are_left_out():
    # Exactly one 1 km square: its eight neighbours share an edge or a corner
    # with it but no area.
    zones = bng_squares(area(box(100_000, 200_000, 101_000, 201_000)), 1_000)
    assert zones[["easting", "northing"]].values.tolist() == [[100_000, 200_000]]


def test_the_block_size_does_not_change_the_squares():
    # An irregular area (a triangle off the lattice) with 500 m squares.
    triangle = area(Polygon([(100_130, 200_070), (104_910, 200_380), (101_200, 203_960)]))
    one = bng_squares(triangle, 500, block_m=500)  # every square its own block
    other = bng_squares(triangle, 500, block_m=3_000)
    default = bng_squares(triangle, 500)  # 20 km blocks: one block holds the whole triangle
    for zones in (other, default):
        assert zones["bng_ref"].tolist() == one["bng_ref"].tolist()
        assert zones["area_ha"].round(9).tolist() == one["area_ha"].round(9).tolist()
    assert one["area_ha"].sum() == pytest.approx(triangle.area.iloc[0] / 10_000)  # squares add up to the area


def test_squares_need_one_bng_area_and_a_block_of_whole_squares():
    with pytest.raises(ValueError, match="EPSG:27700"):
        bng_squares(area(box(0, 50, 1, 51), crs=4326), 1_000)
    two = gpd.GeoDataFrame(geometry=[box(0, 0, 1_000, 1_000), box(2_000, 0, 3_000, 1_000)], crs=27700)
    with pytest.raises(ValueError, match="one dissolved row"):
        bng_squares(two, 1_000)
    with pytest.raises(ValueError, match="multiple"):
        bng_squares(area(box(0, 0, 1_000, 1_000)), 1_000, block_m=1_500)


def test_whole_squares_restore_the_full_square_for_maps():
    zones = bng_squares(area(box(100_000, 200_000, 102_500, 201_500)), 1_000)
    whole = whole_squares(zones, 1_000)
    assert (whole.area == 1_000_000).all()  # every square 1 km2 again
    assert whole["bng_ref"].tolist() == zones["bng_ref"].tolist()
    assert whole["area_ha"].tolist() == zones["area_ha"].tolist()  # the clipped area is kept as a column


def test_squares_must_hold_whole_cells_of_the_raster():
    lcm = Grid(4, 4, Affine(25, 0, 530_000, 0, -25, 180_100), CRS.from_epsg(27700))  # corner on the 25 m lattice
    check_squares_hold_whole_cells(lcm, 500)  # 20 cells a side: passes
    with pytest.raises(ValueError, match="whole 25 m cells"):
        check_squares_hold_whole_cells(lcm, 510)  # 20.4 cells
    shifted = Grid(4, 4, Affine(25, 0, 530_010, 0, -25, 180_100), CRS.from_epsg(27700))  # 10 m off the lattice
    with pytest.raises(ValueError, match="not on the 25 m lattice"):
        check_squares_hold_whole_cells(shifted, 500)

