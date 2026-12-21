"""Tests for src/ukrui/patches.py, mirroring tests/testthat/test-patches.R.

Grids are small; cells are 25 m (0.0625 ha). Masks: 1 = in set, 0 = other
valid cell, 255 = NoData.
"""

import numpy as np
import pytest

from ukrui import MASK_NODATA
from ukrui.patches import (
    enclosure_by_id,
    patch_area,
    patch_area_by_id,
    patch_class_shares,
    patch_ids,
    perimeter_sides_by_id,
    settlement_layer_name,
    settlement_mask,
    settlement_masks,
    settlement_patch_ids,
    vegetation_enclosure,
    water_bridges,
)

CELL_HA = 0.0625
ND = MASK_NODATA


def mask_of(classes, codes):
    """Mask from an LCM class grid (0 = NoData), like R's class_mask().

    Stands in for the masks module until that is ported.
    """
    classes = np.asarray(classes)
    mask = np.isin(classes, codes).astype(np.uint8)
    mask[classes == 0] = ND
    return mask


def enclosure_grid(classes, min_settlement_ha=0):
    """Enclosure of vegetation (class 4), with settlement = built (20)
    patches of at least min_settlement_ha and barrier = water (14), as the
    R helper enclosure_grid()."""
    settlement = settlement_mask(mask_of(classes, [20]), min_settlement_ha, CELL_HA)
    ids, n = patch_ids(mask_of(classes, [4]))
    return vegetation_enclosure(ids, n, settlement, mask_of(classes, [14]))


def test_patch_ids_joins_diagonal_neighbours_with_8_directions_but_not_4():
    # Two cells touching only at a corner.
    mask = np.array([[1, 0], [0, 1]], dtype=np.uint8)

    _, n8 = patch_ids(mask)
    _, n4 = patch_ids(mask, directions=4)

    assert n8 == 1
    assert n4 == 2


def test_patch_ids_corner_rule_cuts_corner_links_between_two_barrier_cells():
    # Vegetation either side of a one-cell diagonal road line (r): the
    # vegetation cells meet only at corners between line cells.
    #   1 r 0
    #   r 1 r
    #   0 r 1
    road = np.array([[0, 1, 0], [1, 0, 1], [0, 1, 0]], dtype=bool)
    mask = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=np.uint8)

    _, n_plain = patch_ids(mask)
    ids, n_rule = patch_ids(mask, corner_barrier=road)

    assert n_plain == 1
    assert n_rule == 3
    assert sorted(ids[mask == 1]) == [1, 2, 3]
    # One barrier cell beside the corner is not enough to cut it.
    _, n_one = patch_ids(mask, corner_barrier=np.array([[0, 1, 0], [0, 0, 0], [0, 0, 0]], dtype=bool))
    assert n_one == 1


def test_patch_ids_corner_rule_matches_plain_labelling_without_blocked_corners():
    rng = np.random.default_rng(0)
    mask = (rng.random((60, 80)) < 0.45).astype(np.uint8)
    mask[rng.random(mask.shape) < 0.05] = ND
    ids_plain, n_plain = patch_ids(mask)
    ids_rule, n_rule = patch_ids(mask, corner_barrier=np.zeros(mask.shape, bool))

    # Same partition of cells and same numbering (raster order of first cell).
    assert n_rule == n_plain
    np.testing.assert_array_equal(ids_rule, ids_plain)


def test_patch_ids_corner_rule_splits_a_patch_along_a_diagonal_road_line():
    # Vegetation everywhere except a one-cell diagonal line (corner-only steps).
    size = 12
    # Both orientations, as each 2 x 2 block has two corner links.
    for road in (np.eye(size, dtype=bool), np.fliplr(np.eye(size, dtype=bool))):
        mask = (~road).astype(np.uint8)

        assert patch_ids(mask)[1] == 1  # corners join the two triangles
        assert patch_ids(mask, corner_barrier=road)[1] == 2
        assert patch_ids(mask, directions=4, corner_barrier=road)[1] == 2


def test_patch_ids_corner_rule_needs_a_matching_shape():
    with pytest.raises(ValueError):
        patch_ids(np.ones((2, 2), np.uint8), corner_barrier=np.zeros((3, 3), bool))


def test_patch_ids_labels_only_mask_cells():
    mask = np.array([[1, 1, 0, 1], [1, 0, ND, 0]], dtype=np.uint8)

    ids, n = patch_ids(mask)

    assert ids.dtype == np.int32
    assert n == 2
    # 0 (other valid) and NoData cells are not patch cells.
    np.testing.assert_array_equal(ids > 0, mask == 1)


def test_patch_ids_is_all_zero_for_a_mask_with_no_cells_in_the_set():
    mask = np.array([[0, 0], [0, ND]], dtype=np.uint8)

    ids, n = patch_ids(mask)

    assert n == 0
    assert not ids.any()


def test_patch_ids_rejects_other_connectivity():
    with pytest.raises(ValueError):
        patch_ids(np.zeros((2, 2), dtype=np.uint8), directions=6)


def test_patch_area_gives_patch_hectares_on_patch_cells_and_nan_elsewhere():
    # A 3-cell patch, a 1-cell patch, a non-patch valid cell and NoData:
    # the same grid as the R test.
    mask = np.array([[1, 1, 0, 1], [1, 0, ND, 0]], dtype=np.uint8)
    ids, n = patch_ids(mask)

    area = patch_area(ids, n, CELL_HA)

    assert area.dtype == np.float32
    np.testing.assert_array_equal(
        area,
        np.array(
            [[0.1875, 0.1875, np.nan, 0.0625], [0.1875, np.nan, np.nan, np.nan]],
            dtype=np.float32,
        ),
    )


def test_patch_area_by_id_is_nan_for_id_zero():
    mask = np.array([[1, 0], [0, 0]], dtype=np.uint8)
    ids, n = patch_ids(mask)

    by_id = patch_area_by_id(ids, n, CELL_HA)

    assert np.isnan(by_id[0])
    assert by_id[1] == CELL_HA


# ---- settlement_mask -----------------------------------------------------------


def test_settlement_mask_keeps_built_patches_at_or_above_the_minimum_size():
    built = mask_of([[20, 20, 4, 20], [20, 4, 0, 4]], [20])

    # 0.1875 ha patch kept, 0.0625 ha patch dropped to 0, NoData stays 255.
    np.testing.assert_array_equal(
        settlement_mask(built, 0.1, CELL_HA),
        np.array([[1, 1, 0, 0], [1, 0, ND, 0]], dtype=np.uint8),
    )
    # A minimum of 0 returns the built mask; the threshold is inclusive.
    np.testing.assert_array_equal(settlement_mask(built, 0, CELL_HA), built)
    np.testing.assert_array_equal(settlement_mask(built, 0.0625, CELL_HA), built)


def test_settlement_masks_gives_one_named_layer_per_minimum_size():
    built = mask_of([[4, 20, 20, 1], [4, 14, 20, 1], [3, 3, 3, 0]], [20])

    settlements = settlement_masks(built, [0, 1], CELL_HA)

    assert list(settlements) == ["settlement_0ha", "settlement_1ha"]
    # The 3-cell patch (0.1875 ha) is below 1 ha: no settlement cells.
    np.testing.assert_array_equal(settlements["settlement_1ha"], np.where(built == ND, ND, 0))
    np.testing.assert_array_equal(settlements["settlement_0ha"], built)



# ---- water bridges --------------------------------------------------------------


def two_blocks(gap_cells, gap_is_water=True):
    """7-row grid: two 3-column built blocks either side of a gap of
    gap_cells columns, the gap water or grassland. Returns (built, water)."""
    built = np.zeros((7, 6 + gap_cells), np.uint8)
    built[:, :3] = 1
    built[:, 3 + gap_cells:] = 1
    water = np.zeros(built.shape, bool)
    water[:, 3:3 + gap_cells] = gap_is_water
    return built, water


def test_water_bridges_fill_narrow_water_between_built_cells():
    built, water = two_blocks(2)

    bridge = water_bridges(built, water, radius_cells=2)

    # Closing with a radius-2 disk fills the 2-column gap; rows 0-1 and 5-6
    # are not filled because erosion treats beyond the raster edge as not
    # built (border_value 0), so rows 2-4 of both gap columns are bridges.
    expected = np.zeros(built.shape, bool)
    expected[2:5, 3:5] = True
    np.testing.assert_array_equal(bridge, expected)


def test_water_bridges_never_cross_land():
    built, water = two_blocks(2, gap_is_water=False)

    # The same gap as grassland: the closing fills it, but no cell is water.
    assert not water_bridges(built, water, radius_cells=2).any()


def test_water_bridges_reach_gaps_up_to_twice_the_radius():
    built, water = two_blocks(3)

    # Radius 1 dilates one cell each side, covering 2 of the 3 gap columns:
    # no bridge. Radius 2 covers up to 4 columns: the gap is bridged.
    assert not water_bridges(built, water, radius_cells=1).any()
    assert water_bridges(built, water, radius_cells=2).any()
    # Radius 0 bridges nothing.
    assert not water_bridges(built, water, radius_cells=0).any()


def test_water_bridges_need_matching_shapes_and_a_valid_radius():
    built, water = two_blocks(2)
    with pytest.raises(ValueError, match="shape"):
        water_bridges(built, water[:, :-1], radius_cells=2)
    with pytest.raises(ValueError, match="radius"):
        water_bridges(built, water, radius_cells=-1)


def test_settlement_patch_ids_join_across_bridges_but_give_bridges_no_id():
    built, water = two_blocks(2)
    bridge = water_bridges(built, water, radius_cells=2)

    ids, n = settlement_patch_ids(built, bridge)

    # Both blocks get the one id; bridge and gap cells get 0.
    assert n == 1
    np.testing.assert_array_equal(ids, built.astype(np.int32))
    # Without a bridge the blocks are two patches.
    assert settlement_patch_ids(built)[1] == 2
    with pytest.raises(ValueError, match="shape"):
        settlement_patch_ids(built, bridge[:, :-1])


def test_bridged_settlement_area_counts_built_cells_only():
    built, water = two_blocks(2)
    bridge = water_bridges(built, water, radius_cells=2)

    # Each block is 21 cells (1.3125 ha); joined they are 42 cells
    # (2.625 ha), the 6 bridge cells adding nothing. A 2 ha minimum keeps
    # both blocks only when bridged; 2.7 ha would need the bridges counted.
    np.testing.assert_array_equal(settlement_mask(built, 2, CELL_HA, bridge=bridge), built)
    assert not settlement_mask(built, 2, CELL_HA).any()
    assert not settlement_mask(built, 2.7, CELL_HA, bridge=bridge).any()
    masks = settlement_masks(built, [2], CELL_HA, bridge=bridge)
    np.testing.assert_array_equal(masks["settlement_2ha"], built)


def test_settlement_layer_name_keeps_decimal_sizes():
    # 0.4 ha (LCM's 0.5 ha mapping unit less rasterisation slack) must name
    # its layer as the Snakefile's min_ha wildcard writes it.
    assert settlement_layer_name(0.4) == "settlement_0.4ha"
    assert settlement_layer_name(5) == "settlement_5ha"
    assert settlement_layer_name(5.0) == "settlement_5ha"


# ---- vegetation_enclosure ------------------------------------------------------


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


# ---- patch_class_shares --------------------------------------------------------


def test_patch_class_shares_gives_each_groups_share_of_every_patch():
    #    1  4  4 20
    #    3 NA 20 20
    #   20 20 20  2
    # Patch A: one woodland, two improved grassland, one arable cell.
    # Patch B: one coniferous cell.
    classes = np.array([[1, 4, 4, 20], [3, 0, 20, 20], [20, 20, 20, 2]])
    ids, n = patch_ids(mask_of(classes, [1, 2, 3, 4]))
    groups = {"deciduous_woodland": [1], "coniferous_woodland": [2],
              "arable": [3], "improved_grassland": [4]}

    shares = patch_class_shares(ids, n, classes, groups).set_index("patch_id")

    assert list(shares.columns) == list(groups)
    assert len(shares) == 2
    np.testing.assert_array_equal(shares.loc[ids[0, 0]], [0.25, 0, 0.25, 0.5])
    np.testing.assert_array_equal(shares.loc[ids[2, 3]], [0, 1, 0, 0])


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
