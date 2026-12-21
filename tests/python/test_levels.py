"""Tests for ukrui.levels: level coding, strips, nearest lookup and the
zone table of level combinations, on small synthetic grids."""

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from affine import Affine
from rasterio.crs import CRS
from shapely.geometry import box

from ukrui.io import Grid
from ukrui.levels import (
    NO_SETTLEMENT, TOO_LARGE, count_met, halo_rows, level_combination_areas, nearest_levels, strip_grid, strips,
    sum_strips, town_level,
)

CELL = 25.0


def grid(width, height):
    """A BNG grid with its top-left corner at (0, height * CELL)."""
    return Grid(width=width, height=height, transform=Affine(CELL, 0, 0, 0, -CELL, height * CELL),
                crs=CRS.from_epsg(27700))


def zones(polygons):
    return gpd.GeoDataFrame({"zone": [f"z{i}" for i in range(len(polygons))]}, geometry=polygons, crs=27700)


def test_count_met_counts_reach_values_within_and_thresholds_reached():
    distance = np.array([0.0, 30.0, 100.0, 101.0, np.inf, np.nan])
    # 0 m is within all three d; 30 m within 50 and 100; 100 m within 100
    # only; 101 m, Inf and NaN within none.
    assert count_met(distance, [25, 50, 100]).tolist() == [3, 2, 1, 0, 0, 0]
    share = np.array([0.4, 0.5, 0.65, np.nan])
    # 0.4 meets neither; 0.5 meets 0.5 (at least); 0.65 both; NaN none.
    assert count_met(share, [0.5, 0.6], above=True).tolist() == [0, 1, 2, 0]


def test_town_level_counts_thresholds_strictly_exceeded_and_marks_large_settlements():
    distance = np.array([1000.0, 2000.0, 2001.0, 12000.0, np.nan], dtype=np.float32)
    # Strictly beyond: 2000 m is not beyond 2 km, 2001 m is; 12 km is beyond
    # all three; NaN marks a settlement too large to be isolated.
    assert town_level(distance, [2000, 5000, 10000]).tolist() == [0, 0, 1, 3, TOO_LARGE]


def test_strips_cover_every_row_once_with_halos_clipped_to_the_raster():
    parts = strips(height=10, strip_rows=4, halo_rows=2)
    assert [(s.core_start, s.core_stop) for s in parts] == [(0, 4), (4, 8), (8, 10)]  # last strip short
    # Each core plus 2 rows either side, cut at rows 0 and 10.
    assert [(s.read_start, s.read_stop) for s in parts] == [(0, 6), (2, 10), (6, 10)]
    rows = np.arange(10)
    assert np.concatenate([rows[s.read_start:s.read_stop][s.core] for s in parts]).tolist() == rows.tolist()
    with pytest.raises(ValueError):
        strips(10, 0, 1)


def test_halo_rows_round_the_reach_up_to_whole_cells():
    assert halo_rows(500, 25) == 20  # 500 / 25
    assert halo_rows(510, 25) == 21  # 20.4 rows, rounded up


def test_strip_grid_starts_at_its_first_row():
    g = grid(4, 10)
    part = strip_grid(g, row_start=3, rows=2)
    assert (part.height, part.width) == (2, 4)
    assert part.transform.f == g.transform.f - 3 * CELL  # top edge 3 rows (75 m) further south


def test_nearest_levels_copy_the_nearest_settlement_cells_levels():
    width = 3
    # Rows 2-4 of a raster were read; settlement levels over those rows.
    size = np.arange(9, dtype=np.uint8).reshape(3, 3)
    # Global flat indices: row 2 col 0 = 6; row 4 col 2 = 14; -1 = none.
    nearest = np.array([[6, 14, -1]])
    has_source = np.array([[True, True, True]])
    out = nearest_levels({"size": size}, nearest, has_source, read_start=2, width=width)
    # Index 6 is the first cell read (size 0); 14 is row 4, column 2, the
    # last cell read (size 8); -1 has no settlement in reach.
    assert out["size"].tolist() == [[0, 8, NO_SETTLEMENT]]
    # Cells not looked up get NO_SETTLEMENT even with a nearest cell.
    out = nearest_levels({"size": size}, nearest, np.array([[False, True, True]]), read_start=2, width=width)
    assert out["size"].tolist() == [[NO_SETTLEMENT, 8, NO_SETTLEMENT]]


def test_nearest_levels_refuse_a_nearest_cell_outside_the_rows_read():
    size = np.zeros((2, 3), dtype=np.uint8)
    with pytest.raises(ValueError, match="halo"):
        # Index 0 is row 0, above the rows read (from row 1).
        nearest_levels({"size": size}, np.array([[0]]), np.array([[True]]), read_start=1, width=3)


def test_level_combination_areas_give_each_zones_area_by_combination():
    g = grid(4, 2)
    a = np.array([[1, 1, 2, 2], [1, 1, 2, 0]], dtype=np.uint8)
    b = np.array([[0, 0, 0, 1], [0, 0, 0, 0]], dtype=np.uint8)
    include = np.array([[True, True, True, True], [True, True, True, False]])
    # Left zone covers columns 0-1, right zone columns 2-3.
    z = zones([box(0, 0, 2 * CELL, 2 * CELL), box(2 * CELL, 0, 4 * CELL, 2 * CELL)])
    table = level_combination_areas({"a": a, "b": b}, include, g, z, "zone")
    got = {(r.zone, r.a, r.b): round(r.area_ha, 6) for r in table.itertuples()}
    cell = CELL * CELL / 10_000
    # Left zone: four cells with a = 1, b = 0. Right zone: cells (0, 2) and
    # (1, 2) with (2, 0), cell (0, 3) with (2, 1); cell (1, 3) is left out.
    assert got == {("z0", 1, 0): 4 * cell, ("z1", 2, 0): 2 * cell, ("z1", 2, 1): cell}


def test_level_combination_areas_weight_cells_by_zone_coverage():
    g = grid(2, 1)
    a = np.array([[1, 2]], dtype=np.uint8)
    # The zone covers half of each cell.
    z = zones([box(0, 0, 2 * CELL, CELL / 2)])
    table = level_combination_areas({"a": a}, np.ones((1, 2), bool), g, z, "zone")
    cell = CELL * CELL / 10_000
    assert sorted(table["area_ha"].round(6)) == [round(cell / 2, 6)] * 2  # half a cell for a = 1 and a = 2


def test_strips_summed_equal_the_whole_raster():
    rng = np.random.default_rng(1)
    g = grid(6, 9)
    a = rng.integers(0, 3, (9, 6)).astype(np.uint8)
    b = rng.integers(0, 2, (9, 6)).astype(np.uint8)
    include = rng.random((9, 6)) > 0.2
    # Zones cut across strip boundaries.
    z = zones([box(0, 0, 3 * CELL, 9 * CELL), box(3 * CELL, 0, 6 * CELL, 4.5 * CELL),
               box(3 * CELL, 4.5 * CELL, 6 * CELL, 9 * CELL)])
    whole = level_combination_areas({"a": a, "b": b}, include, g, z, "zone")
    parts = [level_combination_areas({"a": a[s.core_start:s.core_stop], "b": b[s.core_start:s.core_stop]},
                                     include[s.core_start:s.core_stop],
                                     strip_grid(g, s.core_start, s.core_stop - s.core_start), z, "zone")
             for s in strips(9, 2, 0)]
    keys = ["zone", "a", "b"]
    expected = sum_strips([whole], "zone").sort_values(keys).reset_index(drop=True)
    pd.testing.assert_frame_equal(sum_strips(parts, "zone").sort_values(keys).reset_index(drop=True), expected,
                                  check_dtype=False)


def test_level_combination_areas_with_no_cells_or_no_zones_are_empty():
    g = grid(2, 2)
    a = np.ones((2, 2), dtype=np.uint8)
    z = zones([box(0, 0, 2 * CELL, 2 * CELL)])
    assert level_combination_areas({"a": a}, np.zeros((2, 2), bool), g, z, "zone").empty
    far = zones([box(10_000, 10_000, 10_100, 10_100)])
    assert level_combination_areas({"a": a}, np.ones((2, 2), bool), g, far, "zone").empty
    with pytest.raises(ValueError):
        sum_strips([], "zone")


from ukrui.levels import LevelSpec, level_table  # noqa: E402

SPEC = LevelSpec(reach_m=[25, 50], large_patch_ha=[50], min_settlement_ha=[20, 50], town_ha=[100, 200],
                 town_distance_m=[2000, 5000], nearby_ha=100, nearby_distance_m=2000, share_min=[0.5, 0.6],
                 ratio_min=[2], n_island_sets=1)


def synthetic_inputs(height=12, width=6, seed=0):
    """Settlement in columns 0-1, vegetation in columns 2-5. Each vegetation
    cell's nearest settlement cell is column 1 of its row, (c - 1) * 25 m
    away; other inputs are random."""
    rng = np.random.default_rng(seed)
    shape = (height, width)
    cols = np.broadcast_to(np.arange(width), shape)
    rows = np.broadcast_to(np.arange(height)[:, None], shape)
    settlement = (cols < 2).astype(np.uint8)
    vegetation = 1 - settlement
    arrays = {
        "settlement": settlement,
        "vegetation": vegetation,
        "distance_L0": np.where(settlement == 1, (2 - cols) * 25.0, 0.0),
        "distance_L50": rng.choice([25.0, 50.0, np.inf], shape),
        "settlement_area": rng.choice([5.0, 30.0, 80.0], shape),
        "town_100ha": rng.choice([1000.0, 3000.0, np.nan], shape),
        "town_200ha": rng.choice([1000.0, 6000.0, np.nan], shape),
        "share": rng.random(shape),
        "ratio": rng.random(shape) * 4,
        "island_1": np.where((cols == 5) & (rows < 4), 0.0, rng.choice([25.0, np.inf], shape)),
        "settlement_distance": np.where(vegetation == 1, (cols - 1) * 25.0, 0.0),
        "nearest": np.where(vegetation == 1, rows * width + 1, -1).astype(np.int32),
    }
    return arrays, grid(width, height)


def reader(arrays):
    return lambda key, start, stop: arrays[key][start:stop]


def one_zone(g):
    return zones([box(0, 0, g.width * CELL, g.height * CELL)])


def test_level_table_in_strips_equals_one_strip():
    arrays, g = synthetic_inputs()
    whole = level_table(reader(arrays), g, one_zone(g), "zone", SPEC, strip_rows=g.height)
    parts = level_table(reader(arrays), g, one_zone(g), "zone", SPEC, strip_rows=3)
    keys = [c for c in whole.columns if c != "area_ha"]
    pd.testing.assert_frame_equal(parts.sort_values(keys).reset_index(drop=True),
                                  whole.sort_values(keys).reset_index(drop=True))


def test_level_table_vegetation_cells_carry_their_nearest_settlement_cells_levels():
    arrays, g = synthetic_inputs(height=1)
    table = level_table(reader(arrays), g, one_zone(g), "zone", SPEC, strip_rows=1)
    settlement = table[table.kind == "settlement"]
    vegetation = table[table.kind == "vegetation"]
    # Column 1 (25 m from vegetation) and column 0 (50 m) are both in reach.
    assert settlement["area_ha"].sum() == pytest.approx(2 * CELL * CELL / 10_000)  # columns 0 and 1
    assert settlement["veg_reach"].isna().all()
    # Columns 2 and 3 are within 50 m of settlement and take column 1's
    # levels; columns 4 and 5 are out of reach, but column 5 of row 0 is in
    # an island patch, so it is kept with no settlement levels.
    col1 = settlement[settlement.reach_L0 == 2].iloc[0]
    in_reach = vegetation[vegetation.veg_reach > 0]
    assert len(in_reach) == 2  # columns 2 (veg_reach 2) and 3 (veg_reach 1): different rows
    for name in SPEC.settlement_columns():
        assert (in_reach[name] == col1[name]).all()
    island_only = vegetation[vegetation.veg_reach == 0]
    assert island_only["in_island_1"].tolist() == [1]
    assert island_only["size"].tolist() == [NO_SETTLEMENT]


def test_level_table_leaves_out_settlement_beyond_reach_of_vegetation():
    arrays, g = synthetic_inputs(height=2)
    arrays["distance_L0"] = np.where(arrays["settlement"] == 1, np.inf, 0.0)
    table = level_table(reader(arrays), g, one_zone(g), "zone", SPEC, strip_rows=2)
    assert (table.kind == "vegetation").all()


def test_level_spec_needs_the_nearby_size_among_the_town_sizes():
    arrays, g = synthetic_inputs(height=1)
    spec = LevelSpec(**{**SPEC.__dict__, "nearby_ha": 300})
    with pytest.raises(ValueError, match="nearby_ha"):
        level_table(reader(arrays), g, one_zone(g), "zone", spec, strip_rows=1)
