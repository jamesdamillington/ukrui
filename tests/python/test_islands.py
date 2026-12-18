"""Tests for ukrui.islands: the interface island rule with groups across roads."""

import pandas as pd

from ukrui.islands import island_patch_ids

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
