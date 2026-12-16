"""Tests for src/ukrui/edge_ratio.py, on synthetic landscapes of 25 m cells
where everything that is not settlement is vegetation, unless stated."""

import numpy as np
import pytest

from ukrui import MASK_NODATA
from ukrui.edge_ratio import edge_ratio

CELL = 25.0
SIZE = 81          # cells; the centre cell's 500 m window fits inside
MID = SIZE // 2


def offsets():
    """Row and column distance of every cell from the centre cell."""
    return np.mgrid[:SIZE, :SIZE] - MID


def centre_ratio(is_settlement, radius_m, is_vegetation=None):
    is_vegetation = ~is_settlement if is_vegetation is None else is_vegetation
    ratios = edge_ratio(is_settlement.astype(np.uint8), is_vegetation.astype(np.uint8), [radius_m], CELL)
    return ratios[f"r{radius_m:g}m"][MID, MID]


@pytest.mark.parametrize("angle", [0, 15, 30, 45, 60, 75, 90])
@pytest.mark.parametrize("radius_m", [250, 500])
def test_a_straight_edge_through_the_centre_is_about_1_at_any_angle(angle, radius_m):
    dy, dx = offsets()
    theta = np.radians(angle)
    # Tolerance: up to 5% from the length formula, the rest from window cells.
    assert centre_ratio(dx * np.sin(theta) - dy * np.cos(theta) >= 0, radius_m) == pytest.approx(1, abs=0.1)


def test_the_ratio_falls_away_from_a_straight_edge():
    _, dx = offsets()
    # Edge 200 m from the centre of a 250 m window: chord 2 * 150 m, so 0.6.
    assert centre_ratio(dx >= 8, 250) == pytest.approx(0.6, abs=0.1)
    assert centre_ratio(dx >= 12, 250) == 0


def test_a_compact_5_ha_village_has_the_ratio_of_its_perimeter():
    dy, dx = offsets()
    radius = np.sqrt(50_000 / np.pi)  # 126 m; perimeter 793 m
    village = np.hypot(dy, dx) * CELL <= radius
    assert centre_ratio(village, 250) == pytest.approx(793 / 525, rel=0.1)


def test_fingers_of_settlement_score_well_above_a_straight_edge():
    dy, dx = offsets()
    # 100 m wide strips of settlement and vegetation: an edge every 100 m.
    assert centre_ratio((dx // 4) % 2 == 0, 250) > 3


def test_settlement_beside_land_that_is_not_vegetation_has_no_edge():
    _, dx = offsets()
    assert centre_ratio(dx >= 0, 250, is_vegetation=np.zeros((SIZE, SIZE), bool)) == 0


def test_nodata_cells_are_nan_and_other_cells_are_not():
    settlement = np.array([[1, 0, MASK_NODATA]], dtype=np.uint8)
    vegetation = np.array([[0, 1, MASK_NODATA]], dtype=np.uint8)
    ratio = edge_ratio(settlement, vegetation, [25], CELL)["r25m"]
    np.testing.assert_array_equal(np.isnan(ratio), [[False, False, True]])


def test_overlapping_masks_and_different_grids_are_refused():
    ones = np.ones((2, 2), dtype=np.uint8)
    with pytest.raises(ValueError, match="overlap"):
        edge_ratio(ones, ones, [25], CELL)
    with pytest.raises(ValueError, match="same grid"):
        edge_ratio(ones, np.zeros((2, 3), dtype=np.uint8), [25], CELL)
