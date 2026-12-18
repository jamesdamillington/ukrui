"""Tests for src/ukrui/classic.py."""

import numpy as np
import pytest

from ukrui import MASK_NODATA
from ukrui.classic import classic_levels, large_patch_mask
from ukrui.distances import surface_distance


def test_large_patch_mask_keeps_vegetation_in_patches_at_least_min_ha():
    vegetation = np.array([[1, 1, 0, MASK_NODATA]], np.uint8)
    area = np.array([[10, 4.9, np.nan, np.nan]], np.float32)
    assert large_patch_mask(vegetation, area, min_ha=5).tolist() == [[1, 0, 0, MASK_NODATA]]
    # The threshold is inclusive.
    assert large_patch_mask(vegetation, area, min_ha=10)[0, 0] == 1


def levels(distances, reach_m=100, settlement=1):
    """Level of a single cell given its distance to each patch size."""
    layers = [np.array([[d]], np.float32) for d in distances]
    return classic_levels(np.array([[settlement]], np.uint8), layers, [5, 50, 500], reach_m)[0, 0]


@pytest.mark.parametrize("distances, expected", [
    ((25, 25, 25), 3),
    ((25, 75, 150), 2),
    ((25, 150, 150), 1),
    ((150, 150, 150), 0),
    ((100, 100, np.inf), 2),  # reach is inclusive
])
def test_the_level_is_the_largest_patch_threshold_within_reach(distances, expected):
    assert levels(distances) == expected


def test_only_settlement_cells_are_candidates():
    assert levels((25, 25, 25), settlement=0) == 0
    assert levels((np.nan, np.nan, np.nan), settlement=MASK_NODATA) == 0


def test_thresholds_must_increase_and_match_the_layers():
    cell = np.ones((1, 1))
    with pytest.raises(ValueError, match="increasing"):
        classic_levels(cell, [cell, cell], [50, 5], 100)
    with pytest.raises(ValueError, match="one distance layer"):
        classic_levels(cell, [cell], [5, 50], 100)


def test_a_nearer_small_patch_does_not_hide_a_large_one():
    # Settlement at column 0; a 1-cell (small) patch next to it, a large patch
    # 4 cells away. Distance to any vegetation is 25 m, to the large patch 100 m.
    settlement = np.array([[1, 0, 0, 0, 0, 0]], np.uint8)
    vegetation = np.array([[0, 1, 0, 0, 1, 1]], np.uint8)
    area = np.array([[np.nan, 0.0625, np.nan, np.nan, 50, 50]], np.float32)
    barrier = np.zeros_like(settlement)
    distances = [
        surface_distance(large_patch_mask(vegetation, area, min_ha), barrier, cell_size=25, max_distance=500)
        for min_ha in (5, 50)
    ]
    assert distances[1][0, 0] == 100
    assert classic_levels(settlement, distances, [5, 50], reach_m=100)[0, 0] == 2
    assert classic_levels(settlement, distances, [5, 50], reach_m=75)[0, 0] == 0
