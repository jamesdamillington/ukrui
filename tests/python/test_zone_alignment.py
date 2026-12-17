"""Tests for src/ukrui/zone_alignment.py: settlement on the left half of a
40 x 40 grid of 25 m cells, vegetation on the right, so the edge runs down the
middle (between columns 19 and 20)."""

import numpy as np
import pytest

from ukrui.zone_alignment import boundary_distance, edge_side_cells, near_share, random_shifts, split_share

CELL = 25.0
SIZE = 40
MID = SIZE // 2
COLS = np.tile(np.arange(SIZE), (SIZE, 1))

SETTLEMENT = (COLS < MID).astype(np.uint8)
VEGETATION = (COLS >= MID).astype(np.uint8)
SIDES = edge_side_cells(SETTLEMENT, VEGETATION)
EDGE_CELLS = np.nonzero(COLS == MID - 1)


def zones_split_at(column):
    """Zone 1 left of the column, zone 2 from it onwards."""
    return np.where(COLS < column, 1, 2)


def test_each_side_is_counted_once_from_the_settlement_cell():
    assert sum(len(rows) for rows, *_ in SIDES) == SIZE
    cols = np.concatenate([cols for _, cols, *_ in SIDES])
    assert set(cols) == {MID - 1}


def test_boundary_along_the_edge_splits_every_side():
    assert split_share(SIDES, zones_split_at(MID)) == 1


def test_boundary_elsewhere_splits_none_until_the_edge_is_moved_onto_it():
    zones = zones_split_at(MID + 5)
    assert split_share(SIDES, zones) == 0
    assert split_share(SIDES, zones, shift=(0, 5)) == 1


def test_boundary_crossing_the_edge_at_right_angles_does_not_split_it():
    assert split_share(SIDES, zones_split_at(MID).T) == 0


def test_sides_outside_all_zones_are_left_out():
    zones = zones_split_at(MID)
    zones[: MID] = 0
    assert split_share(SIDES, zones) == 1
    assert np.isnan(split_share(SIDES, np.zeros_like(zones)))
    # Moved wholly beyond the raster.
    assert np.isnan(split_share(SIDES, zones, shift=(0, SIZE)))


def test_distance_is_measured_to_cells_on_the_boundary():
    distance = boundary_distance(zones_split_at(MID), CELL)
    assert distance[0, MID - 1] == distance[0, MID] == 0
    assert distance[0, MID + 4] == 4 * CELL
    assert np.isinf(boundary_distance(np.ones((5, 5), int), CELL)).all()


def test_near_share_depends_on_the_distance_given():
    zones = zones_split_at(MID + 4)  # boundary cells 4 columns from the edge cells
    distance = boundary_distance(zones, CELL)
    assert near_share(EDGE_CELLS, distance, zones, within_m=75) == 0
    assert near_share(EDGE_CELLS, distance, zones, within_m=100) == 1
    assert near_share(EDGE_CELLS, distance, zones, within_m=75, shift=(0, 4)) == 1


def test_random_shifts_stay_within_the_range_and_repeat_with_the_seed():
    shifts = random_shifts(200, 250, 1000, CELL, np.random.default_rng(1))
    length = np.hypot(*np.transpose(shifts)) * CELL
    assert length.min() >= 250 - CELL and length.max() <= 1000 + CELL
    assert shifts == random_shifts(200, 250, 1000, CELL, np.random.default_rng(1))


def test_masks_on_different_grids_are_refused():
    with pytest.raises(ValueError, match="same grid"):
        edge_side_cells(SETTLEMENT, VEGETATION[:-1])
