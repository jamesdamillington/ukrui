"""Tests for src/ukrui/roads.py. Cells are 25 m; masks are 1 / 0 / 255."""

import geopandas as gpd
import numpy as np
import pytest
from affine import Affine
from rasterio.crs import CRS
from shapely.geometry import LineString

from ukrui import MASK_NODATA
from ukrui.io import Grid
from ukrui.roads import (
    centreline_distance,
    read_road_links,
    relabel_built,
    ribbon_cells,
    road_footprint,
    road_lines,
    within_settlement,
)

CELL = 25.0
ND = MASK_NODATA


def grid_of(height, width):
    """A height x width grid of 25 m cells with its top-left corner at (0, height * 25)."""
    return Grid(width, height, Affine(CELL, 0, 0, 0, -CELL, height * CELL), CRS.from_epsg(27700))


def row_line(grid, row, col0=0, col1=None):
    """A centreline along the centres of one row, from column col0 to col1."""
    col1 = grid.width - 1 if col1 is None else col1
    y = (grid.height - row - 0.5) * CELL
    return gpd.GeoDataFrame({"class": ["Motorway"], "formOfWay": ["Collapsed Dual Carriageway"]},
                            geometry=[LineString([((col0 + 0.5) * CELL, y), ((col1 + 0.5) * CELL, y)])],
                            crs=grid.crs)


def relabel(built_mask, links, grid, half_width_m=12.0):
    """relabel_built() with the decided settings (50 m closing, 90% within 50 m)."""
    return relabel_built(built_mask, road_footprint(links, grid, half_width_m), centreline_distance(links, grid),
                         CELL, closing_radius_m=50, ribbon_distance_m=50, ribbon_share=0.9)


# ---- footprint and distance -------------------------------------------------


def test_footprint_takes_cells_whose_centre_is_within_the_half_width():
    grid = grid_of(11, 8)
    footprint = road_footprint(row_line(grid, 5), grid, half_width_m=30)

    # Rows 4-6 have centres 25 m or less from the line; rows 3 and 7 are 50 m away.
    np.testing.assert_array_equal(np.flatnonzero(footprint.any(axis=1)), [4, 5, 6])
    assert footprint[4:7].all()


def test_centreline_distance_is_zero_on_the_line_and_grows_by_cell():
    grid = grid_of(11, 8)
    distance = centreline_distance(row_line(grid, 5), grid)

    np.testing.assert_allclose(distance[:, 3], 25 * np.abs(np.arange(11) - 5))


def test_no_links_give_an_empty_footprint_and_infinite_distance():
    grid = grid_of(4, 4)
    empty = row_line(grid, 1).iloc[0:0]

    assert not road_footprint(empty, grid, 25).any()
    assert np.isinf(centreline_distance(empty, grid)).all()


# ---- within or between settlements -------------------------------------------


def test_a_road_through_a_town_stays_settlement():
    grid = grid_of(15, 12)
    built = np.ones((15, 12), np.uint8)  # town everywhere, road along row 7

    out = relabel(built, row_line(grid, 7), grid)

    assert out["built"].all() and not out["road"].any()


def test_a_road_through_countryside_becomes_road():
    grid = grid_of(15, 12)
    built = np.zeros((15, 12), np.uint8)
    built[7] = 1  # only the road is built

    out = relabel(built, row_line(grid, 7), grid)

    np.testing.assert_array_equal(out["road"][7], 1)
    assert not out["built"].any()


def test_a_road_along_a_town_edge_becomes_road_and_the_town_stays():
    grid = grid_of(15, 12)
    built = np.zeros((15, 12), np.uint8)
    built[:8] = 1  # town in rows 0-6, road in row 7, fields below

    out = relabel(built, row_line(grid, 7), grid)

    np.testing.assert_array_equal(out["road"][7], 1)
    assert out["built"][:7].all()


def test_closing_keeps_a_road_in_a_gap_under_about_100_m():
    road_built = np.zeros((15, 12), bool)
    road_built[6:8] = True  # a road two cells (50 m) wide
    nonroad = np.zeros((15, 12), bool)
    nonroad[:6] = nonroad[8:] = True  # built land on both sides

    within = within_settlement(nonroad, road_built, closing_radius_m=50, cell_size=CELL)

    np.testing.assert_array_equal(within, road_built)


def test_a_junction_made_only_of_road_fills_as_a_hole():
    # A road block 8 cells (200 m) wide inside a town: too wide for the
    # 50 m closing, but a hole made entirely of road.
    road_built = np.zeros((20, 20), bool)
    road_built[6:14, 6:14] = True
    nonroad = ~road_built

    within = within_settlement(nonroad, road_built, closing_radius_m=50, cell_size=CELL)

    np.testing.assert_array_equal(within, road_built)


def test_a_junction_holding_non_built_land_is_not_filled():
    # Same block, but with a 2 x 2 grass island in the middle: the hole is
    # not all road, so only what the closing reaches stays settlement.
    road_built = np.zeros((20, 20), bool)
    road_built[6:14, 6:14] = True
    road_built[9:11, 9:11] = False  # grass island
    nonroad = np.ones((20, 20), bool)
    nonroad[6:14, 6:14] = False

    within = within_settlement(nonroad, road_built, closing_radius_m=50, cell_size=CELL)

    assert within.sum() < road_built.sum()
    assert not within[8:12, 8:12].any()  # the road ring next to the island
    assert not within[~road_built].any()  # never a non-road cell


# ---- ribbons -------------------------------------------------------------------


def test_a_ribbon_beside_the_road_becomes_road_and_a_hamlet_stays():
    grid = grid_of(20, 30)
    built = np.zeros((20, 30), np.uint8)
    built[10] = 1  # rural road, row 10
    built[11:13, 2:12] = 1  # ribbon: two cells deep, all within 50 m of the line
    built[11:17, 18:24] = 1  # hamlet: 6 x 6, only its first two rows within 50 m

    out = relabel(built, row_line(grid, 10), grid)

    assert out["road"][11:13, 2:12].all()
    assert out["built"][11:17, 18:24].all()


def test_ribbon_cells_ignores_patches_that_do_not_touch_the_footprint():
    settlement = np.zeros((10, 10), bool)
    settlement[2, 2:6] = True
    footprint = np.zeros((10, 10), bool)
    footprint[8] = True
    centre_m = np.zeros((10, 10))  # everything "near", but not touching

    assert not ribbon_cells(settlement, footprint, centre_m, 50, 0.9).any()


# ---- relabel_built invariants ------------------------------------------------------


def test_relabel_keeps_nodata_and_splits_built_exactly():
    grid = grid_of(20, 30)
    built = np.zeros((20, 30), np.uint8)
    built[10] = 1
    built[11:13, 2:12] = 1
    built[0:8, 0:10] = 1
    built[15:20, 25:30] = ND

    out = relabel(built, row_line(grid, 10), grid)

    for mask in out.values():
        np.testing.assert_array_equal(mask == ND, built == ND)
    assert not ((out["built"] == 1) & (out["road"] == 1)).any()
    np.testing.assert_array_equal((out["built"] == 1) | (out["road"] == 1), built == 1)


def test_relabel_rejects_mismatched_grids():
    with pytest.raises(ValueError, match="same grid"):
        relabel_built(np.zeros((3, 3), np.uint8), np.zeros((3, 4), bool), np.zeros((3, 3)), CELL, 50, 50, 0.9)


# ---- reading OS Open Roads tiles -------------------------------------------------


def test_read_road_links_selects_classes_drops_tunnels_and_clips_to_bounds(tmp_path):
    def tile(name, rows):
        frame = gpd.GeoDataFrame(
            {"class": [r[0] for r in rows], "formOfWay": [r[1] for r in rows], "structure": [r[2] for r in rows]},
            geometry=[LineString([(r[3], 0), (r[3] + 50, 0)]) for r in rows], crs="EPSG:27700")
        frame.to_file(tmp_path / f"{name}_RoadLink.shp")

    tile("AA", [("Motorway", "Collapsed Dual Carriageway", None, 0),
                ("Motorway", "Slip Road", "Road In Tunnel", 100),
                ("A Road", "Dual Carriageway", None, 200),
                ("A Road", "Single Carriageway", None, 300),
                ("B Road", "Single Carriageway", None, 400)])
    tile("BB", [("Motorway", "Collapsed Dual Carriageway", None, 10_000)])  # outside bounds

    links = read_road_links(tmp_path, bounds=(-10, -10, 1_000, 10),
                            selection={"Motorway": None, "A Road": ["Dual Carriageway"]})

    assert sorted(zip(links["class"], links["formOfWay"])) == [
        ("A Road", "Dual Carriageway"), ("Motorway", "Collapsed Dual Carriageway")]


def test_read_road_links_needs_tiles(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_road_links(tmp_path, (0, 0, 1, 1), {"Motorway": None})


def test_road_lines_are_one_cell_wide_and_unbroken():
    from scipy import ndimage

    grid = grid_of(40, 40)
    diagonal = LineString([(30, 30), (970, 560)])  # about 30 degrees
    side_road = LineString([(970, 560), (370, 560)])  # joins the diagonal at a node

    # Two links meeting at a node form one 8-connected line.
    both = road_lines(gpd.GeoDataFrame(geometry=[diagonal, side_road], crs=grid.crs), grid)
    assert ndimage.label(both, structure=np.ones((3, 3)))[1] == 1

    # A single link is never two cells wide (no 2 x 2 block of line cells), so
    # its diagonal steps touch only at corners and 4-connectivity breaks it.
    line = road_lines(gpd.GeoDataFrame(geometry=[diagonal], crs=grid.crs), grid)
    assert not (line[:-1, :-1] & line[1:, :-1] & line[:-1, 1:] & line[1:, 1:]).any()
    assert ndimage.label(line, structure=np.ones((3, 3)))[1] == 1
    assert ndimage.label(line)[1] > 1


def test_road_lines_are_empty_without_links():
    grid = grid_of(3, 4)
    assert not road_lines(gpd.GeoDataFrame(geometry=[], crs=grid.crs), grid).any()
