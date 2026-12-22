"""Tests for ukrui.islands: the interface island rule with groups across roads,
and vegetation enclosure by settlement (moved from test_patches.py
2026-12-22 with the code). Enclosure grids are small; cells are 25 m
(0.0625 ha). Masks: 1 = in set, 0 = other valid cell, 255 = NoData."""

import numpy as np
import pandas as pd
import pytest

from ukrui import MASK_NODATA
from ukrui.islands import (
    island_patch_ids,
    enclosure_by_id,
    perimeter_sides_by_id,
    vegetation_enclosure,
)
from ukrui.masks import class_mask
from ukrui.patches import patch_ids
from ukrui.settlements import settlement_mask

PARAMS = dict(composite="veg", settlement_ha=5.0, enclosure_min=0.75, floor_min=0.25, max_ha=2500)


def sides_table(rows):
    """Island table from (patch_id, area_ha, settlement, other, road_vegetation, barrier) rows."""
    table = pd.DataFrame(rows, columns=["patch_id", "area_ha", "settlement_sides", "other_sides",
                                        "road_vegetation_sides", "barrier_sides"])
    return table.assign(composite="veg", min_settlement_ha=5.0, minor_built_sides=0)


def pairs_table(rows):
    """Road pairs from (patch_id, across_patch_id, sides), listed both ways as the pipeline writes them."""
    table = pd.DataFrame(rows, columns=["patch_id", "across_patch_id", "sides"])
    back = table.rename(columns={"patch_id": "across_patch_id", "across_patch_id": "patch_id"})
    return pd.concat([table, back]).assign(composite="veg", min_settlement_ha=5.0)


def test_a_park_cut_in_two_by_a_road_is_judged_whole():
    # Each half has town on 6 of 10 sides and the other half across the road
    # on 4: 0.6 on its own, but the group has town on all its outer sides.
    sides = sides_table([(1, 100, 6, 0, 4, 0), (2, 100, 6, 0, 4, 0)])
    pairs = pairs_table([(1, 2, 4)])
    assert island_patch_ids(sides, pairs, **PARAMS).tolist() == [1, 2]


def test_a_strip_facing_countryside_across_a_bypass_is_not_an_island():
    # Patch 3: countryside, open on most sides. Patch 2: a strip between town
    # (6 sides) and a bypass with countryside beyond (4 sides). The group is
    # mostly open land and too big.
    sides = sides_table([(3, 5000, 10, 50, 4, 0), (2, 100, 6, 0, 4, 0)])
    pairs = pairs_table([(2, 3, 4)])
    assert island_patch_ids(sides, pairs, **PARAMS).tolist() == []


def test_a_chain_across_roads_that_reaches_the_countryside_is_one_group():
    # 1 and 2 would be an island pair, but 2 also faces countryside 3.
    sides = sides_table([(1, 100, 6, 0, 4, 0), (2, 100, 6, 0, 8, 0), (3, 5000, 10, 50, 4, 0)])
    pairs = pairs_table([(1, 2, 4), (2, 3, 4)])
    assert island_patch_ids(sides, pairs, **PARAMS).tolist() == []


def test_a_patch_that_is_an_island_on_its_own_stays_one_whatever_its_group():
    # Patch 1: town on 36 of 40 sides, countryside across a road on 4 (0.9).
    sides = sides_table([(1, 100, 36, 0, 4, 0), (3, 5000, 10, 50, 4, 0)])
    pairs = pairs_table([(1, 3, 4)])
    assert island_patch_ids(sides, pairs, **PARAMS).tolist() == [1]


def test_group_area_is_the_sum_of_its_members():
    sides = sides_table([(1, 300, 6, 0, 4, 0), (2, 300, 6, 0, 4, 0)])
    pairs = pairs_table([(1, 2, 4)])
    assert island_patch_ids(sides, pairs, **{**PARAMS, "max_ha": 500}).tolist() == []
    assert island_patch_ids(sides, pairs, **{**PARAMS, "max_ha": 600}).tolist() == [1, 2]


def test_groups_follow_the_floor():
    # The pair is enclosed by town apart from water: floor 12 / (12 + 40) < 0.25.
    sides = sides_table([(1, 100, 6, 0, 4, 20), (2, 100, 6, 0, 4, 20)])
    pairs = pairs_table([(1, 2, 4)])
    assert island_patch_ids(sides, pairs, **PARAMS).tolist() == []


def test_without_road_pairs_road_vegetation_sides_are_open_land():
    sides = sides_table([(2, 100, 6, 0, 4, 0)])
    assert island_patch_ids(sides, None, **PARAMS).tolist() == []


# ---- Vegetation enclosure ----------------------------------------------------

CELL_HA = 0.0625
ND = MASK_NODATA


def mask_of(classes, codes):
    """Mask from a small LCM class grid given as nested lists (0 = NoData)."""
    return class_mask(np.asarray(classes), codes)


def enclosure_grid(classes, min_settlement_ha=0):
    """Enclosure of vegetation (class 4), with settlement = built (20)
    patches of at least min_settlement_ha and barrier = water (14), as the
    R helper enclosure_grid()."""
    settlement = settlement_mask(mask_of(classes, [20]), min_settlement_ha, CELL_HA)
    ids, n = patch_ids(mask_of(classes, [4]))
    return vegetation_enclosure(ids, n, settlement, mask_of(classes, [14]))


def test_enclosure_leaves_barrier_sides_out_of_the_denominator():
    # Settlement on three sides, water on the fourth: fully enclosed.
    enclosure = enclosure_grid([[20, 20, 20], [20, 4, 14], [20, 20, 20]])

    assert enclosure[1, 1] == 1
    # Non-vegetation cells are NaN.
    assert np.isnan(np.delete(enclosure, 1, axis=0)).all()


def test_enclosure_counts_other_valid_land_but_not_water_or_nodata():
    # Two-cell patch in the middle row. Sides of (2,2): N and W settlement,
    # S arable (valid, outside the composite). Sides of (2,3): N water, S
    # NoData (both left out), E woodland (valid, outside the composite).
    # 2 settlement sides of 4 counted.
    enclosure = enclosure_grid([[20, 20, 14, 14], [20, 4, 4, 1], [3, 3, 0, 0]])

    np.testing.assert_array_equal(enclosure[1], [np.nan, 0.5, 0.5, np.nan])
    assert np.isnan(np.delete(enclosure, 1, axis=0)).all()


def test_enclosure_is_nan_for_a_patch_bordered_only_by_barrier_and_nodata():
    enclosure = enclosure_grid([[14, 14, 0], [14, 4, 0], [14, 0, 0]])

    assert np.isnan(enclosure).all()


def test_enclosure_ignores_settlements_below_the_minimum_size():
    # One built cell (0.0625 ha) bordering two sides of the patch:
    # settlement at 0 ha, other valid land at 1 ha. Other sides are on the
    # raster edge.
    classes = [[4, 4], [20, 4]]

    assert enclosure_grid(classes, min_settlement_ha=0)[0, 0] == 1
    assert enclosure_grid(classes, min_settlement_ha=1)[0, 0] == 0


def test_enclosure_raises_if_vegetation_overlaps_settlement():
    # Simulates a future grouping in which some built land (e.g. gardens) is
    # also vegetation: class 20 is in both the vegetation and built sets.
    classes = [[4, 20], [20, 4]]
    ids, n = patch_ids(mask_of(classes, [4, 20]))

    with pytest.raises(ValueError, match="disjoint"):
        vegetation_enclosure(ids, n, mask_of(classes, [20]), mask_of(classes, [14]))


def test_enclosure_ignores_diagonal_contact_with_settlement():
    enclosure = enclosure_grid([[4, 1], [1, 20]])

    assert enclosure[0, 0] == 0


def test_enclosure_is_one_value_per_patch_summed_over_its_cells():
    # L-shaped patch of 3 cells: perimeter sides inside the grid are 3 on
    # settlement (20) and 1 on arable (3).
    enclosure = enclosure_grid([[4, 4, 20], [4, 20, 3], [3, 0, 0]])

    np.testing.assert_array_equal(enclosure[[0, 0, 1], [0, 1, 0]], [0.75] * 3)


def test_enclosure_rejects_layers_on_different_grids():
    small = mask_of(np.full((2, 2), 4), [4])
    large = mask_of(np.full((3, 3), 4), [20])
    ids, n = patch_ids(small)

    with pytest.raises(ValueError, match="same grid"):
        enclosure_by_id(ids, n, large, large)


def test_perimeter_sides_tell_a_junction_field_from_a_wedge():
    # A 2 x 2 field (class 4) boxed in by road barrier (14) on three sides
    # and settlement (20) on the fourth, inside a frame of other land (3).
    classes = [
        [3, 3, 3, 3, 3],
        [3, 14, 14, 20, 3],
        [3, 14, 4, 4, 20],
        [3, 14, 4, 4, 20],
        [3, 14, 14, 20, 3],
    ]
    settlement = settlement_mask(mask_of(classes, [20]), 0, CELL_HA)
    ids, n = patch_ids(mask_of(classes, [4]))
    sides = perimeter_sides_by_id(ids, n, settlement, mask_of(classes, [14]))

    assert (sides["settlement"][1], sides["other"][1], sides["barrier"][1]) == (4, 0, 4)
    # Enclosure alone reads it as fully enclosed; the share of the whole
    # perimeter is 0.5, so a floor above 0.5 drops it.
    assert vegetation_enclosure(ids, n, settlement, mask_of(classes, [14]))[2, 2] == 1.0


def test_perimeter_sides_add_up_to_the_perimeter_with_nodata_and_raster_edges():
    rng = np.random.default_rng(3)
    classes = rng.choice([0, 3, 4, 14, 20], size=(30, 40), p=[0.05, 0.25, 0.4, 0.1, 0.2])
    settlement = settlement_mask(mask_of(classes, [20]), 0, CELL_HA)
    veg = mask_of(classes, [4])
    ids, n = patch_ids(veg)
    sides = perimeter_sides_by_id(ids, n, settlement, mask_of(classes, [14]))

    # Perimeter of each patch: 4 sides per cell less 2 per rook pair inside it.
    cells = np.bincount(ids.ravel(), minlength=n + 1)
    inside = (np.bincount(ids[:, 1:][(ids[:, 1:] > 0) & (ids[:, 1:] == ids[:, :-1])], minlength=n + 1)
              + np.bincount(ids[1:, :][(ids[1:, :] > 0) & (ids[1:, :] == ids[:-1, :])], minlength=n + 1))
    perimeter = 4 * cells - 2 * inside
    total = (sides["settlement"] + sides["minor_built"] + sides["other"] + sides["road_vegetation"]
             + sides["barrier"])
    np.testing.assert_array_equal(total[1:], perimeter[1:])


def test_perimeter_sides_need_disjoint_layers():
    classes = [[4, 20]]
    with pytest.raises(ValueError):
        perimeter_sides_by_id(np.array([[1, 1]], np.int32), 1, mask_of(classes, [20]), mask_of(classes, [14]))


def test_built_land_that_is_not_settlement_is_counted_apart_but_stays_in_enclosure():
    # A 2 x 2 park: settlement (20) on its north and west sides, a small
    # built patch (21, below the minimum size) on its east side and arable
    # (3) on its south side. Settlement = class 20 only, standing in for
    # built patches of at least the minimum size.
    classes = [
        [3, 20, 20, 3],
        [20, 4, 4, 21],
        [20, 4, 4, 21],
        [3, 3, 3, 3],
    ]
    settlement = mask_of(classes, [20])
    barrier = mask_of(classes, [14])
    built = mask_of(classes, [20, 21])
    ids, n = patch_ids(mask_of(classes, [4]))

    sides = perimeter_sides_by_id(ids, n, settlement, barrier, built)
    assert [sides[k][1] for k in ("settlement", "minor_built", "other", "barrier")] == [4, 2, 2, 0]
    # The small built sides are counted apart but stay in enclosure's
    # denominator (leaving them out was reverted on 2026-12-18): 4 / (4 + 4),
    # the same as without built_mask, when they count as other land.
    assert enclosure_by_id(ids, n, settlement, barrier, built)[1] == 0.5
    assert enclosure_by_id(ids, n, settlement, barrier)[1] == 0.5
    assert perimeter_sides_by_id(ids, n, settlement, barrier)["minor_built"][1] == 0


def test_built_mask_must_share_the_grid():
    classes = [[4, 20]]
    ids, n = patch_ids(mask_of(classes, [4]))
    with pytest.raises(ValueError, match="built_mask"):
        perimeter_sides_by_id(ids, n, mask_of(classes, [20]), mask_of(classes, [14]),
                              built_mask=np.zeros((2, 2), np.uint8))


def test_road_sides_count_as_what_lies_across_the_road():
    # A park (4) with a road (15) on each side:
    #   north: town (20) across the road -> settlement;
    #   east: arable (3) across a two-cell road -> other;
    #   south: the park itself across the road (the road runs through it) -> not counted;
    #   west: a river (14) across the road -> barrier.
    # 9 = filler outside the study (arable-like other land), away from the park.
    classes = [
        [9, 9, 20, 20, 9, 9, 9],
        [9, 9, 15, 15, 9, 9, 9],
        [14, 15, 4, 4, 15, 15, 3],
        [14, 15, 4, 4, 15, 15, 3],
        [9, 9, 15, 15, 9, 9, 9],
        [9, 9, 4, 4, 9, 9, 9],
    ]
    settlement = mask_of(classes, [20])
    barrier = mask_of(classes, [14])
    road = mask_of(classes, [15])
    vegetation = mask_of(classes, [4])
    vegetation[5, 2:4] = 0  # the cells across the south road are the park's,
    ids, n = patch_ids(vegetation)  # so give them the park's id by hand:
    ids[5, 2:4] = ids[2, 2]
    sides = perimeter_sides_by_id(ids, n, settlement, barrier, road_mask=road)
    park = ids[2, 2]
    # North 2 settlement; east 2 other; west 2 barrier; the south road leads
    # back into the park (2 sides not counted); the two hand-set cells add
    # their own sides: 2 north (road, back into the park: not counted),
    # 2 south (raster edge: barrier), 1 west and 1 east (filler: other).
    got = [sides[k][park] for k in ("settlement", "minor_built", "other", "barrier")]
    assert got == [2, 0, 2 + 2, 2 + 2]
    # Without road_mask the road cells are other land (not barrier here).
    assert perimeter_sides_by_id(ids, n, settlement, barrier)["settlement"][park] == 0


def test_a_road_wider_than_the_look_across_counts_as_other_land():
    # Town across a three-cell road: settlement if up to 3 road cells are
    # crossed, other land if only 2.
    classes = [[4, 15, 15, 15, 20]]
    settlement = mask_of(classes, [20])
    barrier = mask_of(classes, [14])
    road = mask_of(classes, [15])
    ids, n = patch_ids(mask_of(classes, [4]))
    wide = perimeter_sides_by_id(ids, n, settlement, barrier, road_mask=road, road_across_cells=3)
    narrow = perimeter_sides_by_id(ids, n, settlement, barrier, road_mask=road, road_across_cells=2)
    assert (wide["settlement"][1], wide["other"][1]) == (1, 0)
    assert (narrow["settlement"][1], narrow["other"][1]) == (0, 1)
    assert enclosure_by_id(ids, n, settlement, barrier, road_mask=road, road_across_cells=3)[1] == 1.0


def test_road_mask_must_share_the_grid():
    classes = [[4, 20]]
    ids, n = patch_ids(mask_of(classes, [4]))
    with pytest.raises(ValueError, match="road_mask"):
        perimeter_sides_by_id(ids, n, mask_of(classes, [20]), mask_of(classes, [14]),
                              road_mask=np.zeros((2, 2), np.uint8))


def test_another_vegetation_patch_across_a_road_is_counted_with_its_id():
    # Park A (4, west) and park B (4, east) either side of a road (15), each
    # with town (20) to north and south.
    classes = [
        [20, 20, 20, 20, 20],
        [4, 4, 15, 4, 4],
        [20, 20, 20, 20, 20],
    ]
    settlement = mask_of(classes, [20])
    barrier = mask_of(classes, [14])
    road = mask_of(classes, [15])
    ids, n = patch_ids(mask_of(classes, [4]))
    sides, pairs = perimeter_sides_by_id(ids, n, settlement, barrier, road_mask=road, return_road_pairs=True)
    a, b = ids[1, 0], ids[1, 4]
    assert sides["road_vegetation"][a] == 1 and sides["road_vegetation"][b] == 1
    assert sides["other"][a] == 0
    assert sorted(map(tuple, pairs[["patch_id", "across_patch_id", "sides"]].to_numpy())) == sorted([(a, b, 1), (b, a, 1)])
    # In the enclosure raster it counts as open land: 4 / (4 + 1).
    assert enclosure_by_id(ids, n, settlement, barrier, road_mask=road)[a] == pytest.approx(0.8)

