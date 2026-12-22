"""Tests for src/ukrui/settlements.py (moved from test_patches.py 2026-12-22).

Grids are small; cells are 25 m (0.0625 ha). Masks: 1 = in set, 0 = other
valid cell, 255 = NoData.
"""

import numpy as np
import pytest

from ukrui import MASK_NODATA
from ukrui.masks import class_mask
from ukrui.settlements import (
    settlement_layer_name,
    settlement_mask,
    settlement_masks,
    settlement_patch_ids,
    water_bridge_radius_cells,
    water_bridges,
)

CELL_HA = 0.0625
ND = MASK_NODATA


def mask_of(classes, codes):
    """Mask from a small LCM class grid given as nested lists (0 = NoData)."""
    return class_mask(np.asarray(classes), codes)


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


def test_water_bridge_radius_is_half_the_gap_in_cells():
    assert water_bridge_radius_cells(100, 25) == 2  # 100 m / (2 x 25 m)
    assert water_bridge_radius_cells(150, 25) == 3  # 150 m / 50 m
    assert water_bridge_radius_cells(0, 25) == 0    # no bridging
    with pytest.raises(ValueError):
        water_bridge_radius_cells(60, 25)           # 1.2 cells: not a whole radius
    with pytest.raises(ValueError):
        water_bridge_radius_cells(-50, 25)

