"""Tests for ukrui.levels: level coding, strips, nearest lookup and the
zone table of level combinations, on small synthetic grids."""

from dataclasses import replace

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

SPEC = LevelSpec(reach_m=[25, 50], large_patch_ha=[50], size_ha=[20, 50], town_ha=[100, 200],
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
        # All vegetation one patch (id 1), for the enclosing settlement setting.
        "patch_ids": vegetation.astype(np.int32),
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


# ---- enclosing settlement setting of unreached island cells ---------------------

from ukrui.levels import enclosing_settings  # noqa: E402


def ring_town():
    """9 x 9 grid: a ring of settlement (rows and columns 0 and 8) around one
    7 x 7 vegetation island (patch 1). Its 3 x 3 centre is more than 50 m
    (the largest reach in SPEC) from settlement, so it has no nearest
    settlement. The top row is a 30 ha village 1 km from a 100 ha town; the
    rest of the ring an 80 ha village 3 km from it; both 6 km from a 200 ha
    town."""
    n = 9
    rows, cols = np.indices((n, n))
    ring = (rows == 0) | (rows == n - 1) | (cols == 0) | (cols == n - 1)
    top = rows == 0
    to_edge = np.minimum.reduce([rows, cols, n - 1 - rows, n - 1 - cols])
    # Nearest ring cell of each vegetation cell: straight out to the nearest side.
    side = np.argmin(np.stack([rows, cols, n - 1 - rows, n - 1 - cols]), axis=0)
    near_r = np.choose(side, [np.zeros_like(rows), rows, np.full_like(rows, n - 1), rows])
    near_c = np.choose(side, [cols, np.zeros_like(cols), cols, np.full_like(cols, n - 1)])
    arrays = {
        "settlement": ring.astype(np.uint8),
        "vegetation": (~ring).astype(np.uint8),
        "distance_L0": np.where(ring, 25.0, 0.0),
        "distance_L50": np.full((n, n), np.inf),
        "settlement_area": np.where(top, 30.0, np.where(ring, 80.0, np.nan)),
        "town_100ha": np.where(top, 1000.0, np.where(ring, 3000.0, np.nan)),
        "town_200ha": np.where(ring, 6000.0, np.nan),
        "share": np.zeros((n, n)),
        "ratio": np.zeros((n, n)),
        "island_1": np.where(ring, np.inf, 0.0),
        "settlement_distance": np.where(ring, 0.0, to_edge * 25.0),
        "nearest": np.where(ring, -1, near_r * n + near_c).astype(np.int32),
        "patch_ids": np.where(ring, 0, 1).astype(np.uint32),
    }
    return arrays, grid(n, n)


def test_enclosing_settings_take_the_setting_with_most_sides_on_the_island():
    arrays, g = ring_town()
    spec = replace(SPEC, n_island_sets=1)
    for strip_rows in (9, 2):  # whole raster, and strips whose sides cross strip edges
        found = enclosing_settings(reader(arrays), g, spec, strip_rows, enclosing_ha=5)
        # The 80 ha village has 21 sides on the island (west, east and south
        # rows of 7), the 30 ha village 7 (north), so the island takes the
        # 80 ha village's setting: size 2 (meets 20 and 50 ha); town_100ha 1
        # (3 km is beyond 2 km, not 5 km); town_200ha 2 (6 km beyond both);
        # nearby_far 1 (3 km from a 100 ha town, at least 2 km).
        assert found.index.tolist() == [1]
        assert found.loc[1].to_dict() == {"size": 2, "town_100ha": 1, "town_200ha": 2, "nearby_far": 1}
    # Settlements below the enclosing size do not count: at 50 ha only the
    # 80 ha village is left, with the same result; at 100 ha none is.
    assert enclosing_settings(reader(arrays), g, spec, 9, enclosing_ha=50).loc[1, "size"] == 2
    assert enclosing_settings(reader(arrays), g, spec, 9, enclosing_ha=100).empty


def test_enclosing_settings_look_only_at_islands_with_unreached_cells():
    arrays, g = ring_town()
    # Every island cell within 50 m of settlement: no patch is looked up.
    arrays["settlement_distance"] = np.where(arrays["settlement"] == 1, 0.0, 25.0)
    assert enclosing_settings(reader(arrays), g, replace(SPEC, n_island_sets=1), 9, enclosing_ha=5).empty


def test_level_table_gives_unreached_island_cells_their_enclosing_setting_only():
    arrays, g = ring_town()
    spec = replace(SPEC, n_island_sets=1)
    without = level_table(reader(arrays), g, one_zone(g), "zone", spec, strip_rows=9)
    with_fix = level_table(reader(arrays), g, one_zone(g), "zone", spec, strip_rows=2, enclosing_ha=5)

    def centre(table):
        # The 3 x 3 centre: vegetation rows with veg_reach 0.
        return table[(table["kind"] == "vegetation") & (table["veg_reach"] == 0)]

    # Without the fix the centre (9 cells x 0.0625 ha) has no setting.
    assert centre(without)["area_ha"].sum() == pytest.approx(9 * 0.0625)
    assert (centre(without)["size"] == NO_SETTLEMENT).all()
    # With it, the centre takes the 80 ha village's setting columns; its
    # other settlement columns stay NO_SETTLEMENT (form comes from the island).
    c = centre(with_fix)
    assert c["area_ha"].sum() == pytest.approx(9 * 0.0625)
    assert c[["size", "town_100ha", "town_200ha", "nearby_far"]].drop_duplicates().values.tolist() == [[2, 1, 2, 1]]
    assert (c[["reach_L0", "share", "ratio", "island_1"]] == NO_SETTLEMENT).all().all()
    # Every other row is unchanged.
    keys = [col for col in without.columns if col != "area_ha"]
    rest = lambda t: t[~((t["kind"] == "vegetation") & (t["veg_reach"] == 0))].sort_values(keys).reset_index(drop=True)
    pd.testing.assert_frame_equal(rest(with_fix), rest(without), check_dtype=False)


def test_an_island_with_no_settlement_beside_it_takes_its_road_groups_setting():
    from ukrui.islands import road_groups

    arrays, g = ring_town()
    # Split the island at column 4: patch 2 (columns 5-7) keeps the ring
    # beside it; patch 1 (columns 1-3) has its settlement sides replaced by
    # non-settlement land, as if bounded only by roads, and faces patch 2
    # across column 4 (a road). Patch 1's cells are made unreached.
    rows, cols = np.indices(arrays["patch_ids"].shape)
    inner = arrays["patch_ids"] == 1
    arrays["patch_ids"] = np.where(inner & (cols >= 5), 2, np.where(inner & (cols <= 3), 1, 0)).astype(np.uint32)
    road = inner & (cols == 4)
    arrays["vegetation"] = np.where(road, 0, arrays["vegetation"]).astype(np.uint8)
    arrays["island_1"] = np.where(road, np.inf, arrays["island_1"])
    beside_1 = (cols == 0) | ((rows == 0) | (rows == 8)) & (cols <= 4)
    arrays["settlement"] = np.where(beside_1, 0, arrays["settlement"]).astype(np.uint8)
    arrays["settlement_distance"] = np.where(arrays["patch_ids"] == 1, np.inf, arrays["settlement_distance"])
    pairs = pd.DataFrame({"composite": "veg", "min_settlement_ha": 5.0, "patch_id": [1, 2],
                          "across_patch_id": [2, 1], "sides": [7, 7]})
    groups = road_groups(pairs, "veg", 5.0)
    assert groups[1] == groups[2]  # one group across the road

    spec = replace(SPEC, n_island_sets=1)
    without_groups = enclosing_settings(reader(arrays), g, spec, 9, enclosing_ha=5)
    with_groups = enclosing_settings(reader(arrays), g, spec, 9, enclosing_ha=5, groups=groups)
    # On its own, patch 1 has no settlement side, so no setting.
    assert 1 not in without_groups.index
    # With its group, it takes the setting with most sides over patches 1
    # and 2: patch 2 touches the 80 ha village on rows 1-7 of column 8 and
    # columns 5-7 of row 8 (10 sides) and the 30 ha village on columns 5-7
    # of row 0 (3 sides), so the 80 ha village's setting.
    assert with_groups.loc[1].to_dict() == {"size": 2, "town_100ha": 1, "town_200ha": 2, "nearby_far": 1}


def test_road_groups_label_patches_joined_across_roads():
    from ukrui.islands import road_groups

    pairs = pd.DataFrame({"composite": ["veg", "veg", "veg", "other"], "min_settlement_ha": 5.0,
                          "patch_id": [1, 2, 7, 9], "across_patch_id": [2, 3, 8, 10], "sides": 1})
    groups = road_groups(pairs, "veg", 5.0)
    assert groups.index.tolist() == [1, 2, 3, 7, 8]  # other composite left out
    assert groups[1] == groups[2] == groups[3]       # a chain is one group
    assert groups[7] == groups[8] != groups[1]
    assert road_groups(None, "veg", 5.0).empty


# ---- two steps: code raster once, then any zones (2026-12-22) -------------------

from ukrui.levels import CodeBook, is_vegetation_column, level_codes, zone_level_table  # noqa: E402
from ukrui.zonal import _numpy_source  # noqa: E402


def test_code_book_gives_a_combination_the_same_code_in_every_strip():
    book = CodeBook()
    include = np.array([[True, True, True]])
    first = book.encode("settlement", {"a": np.array([[1, 2, 1]], np.uint8)}, include)
    # Two combinations, numbered from 1 in order of appearance: a=1 -> 1, a=2 -> 2.
    assert first.tolist() == [[1, 2, 1]]
    second = book.encode("settlement", {"a": np.array([[2, 3, 1]], np.uint8)}, include)
    # A later strip: a=2 and a=1 keep codes 2 and 1; a=3 is new, so 3.
    assert second.tolist() == [[2, 3, 1]]
    # Vegetation shares the counter, so its first combination is 4, and a
    # cell left out gets 0.
    veg = book.encode("vegetation", {"a": np.array([[1, 1, 1]], np.uint8), "veg_reach": np.array([[2, 2, 2]], np.uint8)},
                      np.array([[True, False, True]]))
    assert veg.tolist() == [[4, 0, 4]]
    lookup = book.lookup(["a", "veg_reach"])
    assert lookup["code"].tolist() == [1, 2, 3, 4]
    assert lookup["kind"].tolist() == ["settlement"] * 3 + ["vegetation"]
    assert lookup["a"].tolist() == [1, 2, 3, 1]  # the levels behind codes 1-4
    assert lookup["veg_reach"].isna().tolist() == [True, True, True, False]  # settlement lacks veg_reach


def test_code_book_refuses_columns_that_change_between_strips():
    book = CodeBook()
    book.encode("settlement", {"a": np.array([[1]], np.uint8)}, np.array([[True]]))
    with pytest.raises(ValueError, match="changed"):
        book.encode("settlement", {"b": np.array([[1]], np.uint8)}, np.array([[True]]))


def test_is_vegetation_column_picks_out_the_vegetation_only_columns():
    spec = replace(SPEC, n_island_sets=2)
    assert [c for c in spec.settlement_columns() if is_vegetation_column(c)] == []
    assert all(is_vegetation_column(c) for c in spec.vegetation_columns())  # veg_reach, in_island_1, in_island_2


def two_step_table(arrays, g, z, spec, strip_rows, **kwargs):
    """level_codes() into an in-memory raster, then zone_level_table()."""
    codes = np.zeros((g.height, g.width), dtype=np.uint32)

    def write(row_start, strip_codes):
        codes[row_start:row_start + strip_codes.shape[0]] = strip_codes

    lookup = level_codes(reader(arrays), g, spec, strip_rows, write, **kwargs)
    return zone_level_table(_numpy_source(codes, g, "levels", nodata=0), g, z, "zone", lookup), codes, lookup


def test_two_steps_give_the_same_table_as_level_table():
    arrays, g = synthetic_inputs()
    # Three zones cut across the 3-row strips (12 rows: strips 0-2, 3-5, ...).
    z = zones([box(0, 0, 3 * CELL, 12 * CELL), box(3 * CELL, 0, 6 * CELL, 5.5 * CELL),
               box(3 * CELL, 5.5 * CELL, 6 * CELL, 12 * CELL)])
    expected = level_table(reader(arrays), g, z, "zone", SPEC, strip_rows=3)
    got, _, _ = two_step_table(arrays, g, z, SPEC, strip_rows=3)
    pd.testing.assert_frame_equal(got, expected)  # same rows, order, dtypes and areas


def test_two_steps_match_level_table_for_enclosed_islands_and_any_strip_size():
    arrays, g = ring_town()
    spec = replace(SPEC, n_island_sets=1)
    expected = level_table(reader(arrays), g, one_zone(g), "zone", spec, strip_rows=2, enclosing_ha=5)
    for strip_rows in (2, 9):  # strips, and the whole raster as one strip
        got, _, _ = two_step_table(arrays, g, one_zone(g), spec, strip_rows, enclosing_ha=5)
        pd.testing.assert_frame_equal(got, expected)


def test_code_raster_codes_only_cells_the_table_counts():
    arrays, g = synthetic_inputs(height=1)
    _, codes, lookup = two_step_table(arrays, g, one_zone(g), SPEC, strip_rows=1)
    # Row 0: columns 0-1 settlement in reach of vegetation; columns 2-3
    # vegetation within 50 m of settlement; column 4 (75 m) out of reach and
    # not in an island; column 5 in an island patch (island_1 = 0).
    assert (codes[0] > 0).tolist() == [True, True, True, True, False, True]
    kinds = lookup.set_index("code").loc[codes[0][codes[0] > 0], "kind"].tolist()
    assert kinds == ["settlement", "settlement", "vegetation", "vegetation", "vegetation"]


def test_level_codes_refuse_cells_that_are_both_settlement_and_vegetation():
    arrays, g = synthetic_inputs(height=1)
    # Column 1 becomes vegetation too, while staying settlement; it is
    # within reach of vegetation (25 m), so it would be coded twice.
    arrays["vegetation"] = arrays["vegetation"].copy()
    arrays["vegetation"][0, 1] = 1
    arrays["settlement_distance"] = np.where(arrays["vegetation"] == 1, 25.0, 0.0)
    with pytest.raises(ValueError, match="both settlement and vegetation"):
        level_codes(reader(arrays), g, SPEC, 1, lambda row, codes: None)
