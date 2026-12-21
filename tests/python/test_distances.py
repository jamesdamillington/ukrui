"""Tests for src/ukrui/distances.py, mirroring the distance tests in
tests/testthat/test-neighbourhood.R. Cells are 25 m."""

import numpy as np
import pytest

from ukrui import MASK_NODATA
from ukrui.distances import (
    straight_distance,
    straight_distances,
    surface_distance,
    surface_distances,
    surface_nearest,
)

CELL = 25.0
CAP = 2500.0
ND = MASK_NODATA
DIAG = np.sqrt(2) * CELL

# Vegetation (1) in the left column, water (13) in the middle column with a
# gap in the bottom row, built land (20) elsewhere.
WATER_WITH_GAP = np.array([
    [1, 20, 13, 20, 20],
    [1, 20, 13, 20, 20],
    [1, 20, 20, 20, 20],
])


def mask_of(classes, codes):
    """Mask from an LCM class grid (0 = NoData), like R's class_mask()."""
    classes = np.asarray(classes)
    mask = np.isin(classes, codes).astype(np.uint8)
    mask[classes == 0] = ND
    return mask


# ---- straight_distance ---------------------------------------------------------


def test_straight_distance_measures_straight_through_water_and_nodata():
    classes = np.array([[1, 0, 13, 20], [20, 20, 20, 20]])

    distance = straight_distance(mask_of(classes, [1]), CELL)

    # The NoData cell is NaN in the output but does not block the distance;
    # diagonals are true Euclidean distances, unlike path distances.
    np.testing.assert_allclose(
        distance,
        [[0, np.nan, 50, 75], [25, np.hypot(25, 25), np.hypot(50, 25), np.hypot(75, 25)]],
        rtol=1e-6,
    )


def test_straight_distance_is_inf_on_valid_cells_when_there_is_no_target():
    distance = straight_distance(mask_of([[20, 0], [20, 20]], [1]), CELL)

    np.testing.assert_array_equal(distance, [[np.inf, np.nan], [np.inf, np.inf]])


# ---- surface_distance ----------------------------------------------------------


def test_surface_distance_routes_around_water_that_straight_distance_crosses():
    vegetation = mask_of(WATER_WITH_GAP, [1])
    water = mask_of(WATER_WITH_GAP, [13])

    surface = surface_distance(vegetation, water, CELL, CAP)
    straight = straight_distance(vegetation, CELL)

    # Top row, fourth column: 75 m in a straight line, but the surface route
    # goes down through the gap in the bottom row and back up.
    assert straight[0, 3] == 75
    assert np.isfinite(surface[0, 3]) and surface[0, 3] > straight[0, 3]
    # Water cells are Inf: surface fire cannot reach them.
    np.testing.assert_array_equal(surface[:2, 2], [np.inf, np.inf])
    # The bottom row is open, so distances there match straight-line distance.
    np.testing.assert_allclose(surface[2], straight[2])


def test_surface_distance_routes_around_nodata_when_it_is_a_barrier():
    # Same layout, but the water column is NoData and there is no water.
    classes = np.where(WATER_WITH_GAP == 13, 0, WATER_WITH_GAP)
    vegetation = mask_of(classes, [1])
    water = mask_of(classes, [13])

    surface = surface_distance(vegetation, water, CELL, CAP, nodata_barrier=True)
    reference = surface_distance(mask_of(WATER_WITH_GAP, [1]), mask_of(WATER_WITH_GAP, [13]), CELL, CAP)

    # Routes match those around the equivalent water column ...
    valid = classes != 0
    np.testing.assert_array_equal(surface[valid], reference[valid])
    # ... but NoData cells stay NaN, not Inf, so they remain distinguishable.
    assert np.isnan(surface[:2, 2]).all()


def test_surface_distance_is_the_default_nodata_barrier():
    classes = np.where(WATER_WITH_GAP == 13, 0, WATER_WITH_GAP)
    vegetation, water = mask_of(classes, [1]), mask_of(classes, [13])

    np.testing.assert_array_equal(
        surface_distance(vegetation, water, CELL, CAP),
        surface_distance(vegetation, water, CELL, CAP, nodata_barrier=True),
    )


def test_surface_distance_treats_nodata_as_passable_when_not_a_barrier():
    classes = np.where(WATER_WITH_GAP == 13, 0, WATER_WITH_GAP)

    surface = surface_distance(mask_of(classes, [1]), mask_of(classes, [13]), CELL, CAP, nodata_barrier=False)

    # Straight across the NoData strip along the top row: 3 cells of 25 m.
    assert surface[0, 3] == 75
    assert np.isnan(surface[:2, 2]).all()


def test_surface_distance_is_inf_for_valid_cells_enclosed_by_nodata_barrier():
    # A built cell ringed by NoData (e.g. a pier end surrounded by unmapped sea).
    classes = np.array([[1, 0, 0, 0], [1, 0, 20, 0], [1, 0, 0, 0]])

    blocked = surface_distance(mask_of(classes, [1]), mask_of(classes, [13]), CELL, CAP, nodata_barrier=True)
    open_ = surface_distance(mask_of(classes, [1]), mask_of(classes, [13]), CELL, CAP, nodata_barrier=False)

    assert blocked[1, 2] == np.inf
    assert open_[1, 2] == 50


def test_surface_distance_is_inf_for_valid_cells_enclosed_by_water():
    classes = np.array([[1, 13, 13, 13], [1, 13, 20, 13], [1, 13, 13, 13]])

    surface = surface_distance(mask_of(classes, [1]), mask_of(classes, [13]), CELL, CAP)

    assert surface[1, 2] == np.inf


def test_surface_distance_uses_the_8_direction_path_metric_and_can_cut_barrier_corners():
    # With block_corners=False this matches terra::gridDist on the same grid
    # (checked 2026-12-14): the centre is reached diagonally between two
    # water cells touching at a corner, and two across one up is
    # 25 + 25 * sqrt(2), not hypot(50, 25).
    classes = np.array([[1, 13, 20], [13, 20, 20], [20, 20, 20]])

    surface = surface_distance(mask_of(classes, [1]), mask_of(classes, [13]), CELL, CAP, block_corners=False)

    np.testing.assert_allclose(
        surface,
        [[0, np.inf, 2 * DIAG], [np.inf, DIAG, DIAG + CELL], [2 * DIAG, DIAG + CELL, 2 * DIAG]],
        rtol=1e-6,
    )


def test_surface_distance_blocks_barrier_corners_by_default():
    # Same grid: the only way out of the vegetation cell is the diagonal
    # between two water cells touching at a corner, which is now refused.
    classes = np.array([[1, 13, 20], [13, 20, 20], [20, 20, 20]])

    surface = surface_distance(mask_of(classes, [1]), mask_of(classes, [13]), CELL, CAP)

    assert surface[0, 0] == 0
    assert np.isinf(surface[classes != 1]).all()


def test_a_one_cell_diagonal_barrier_line_seals_only_when_corners_are_blocked():
    # Vegetation in the top-left corner; a water line one cell wide runs
    # diagonally from bottom-left to top-right, its cells touching only at
    # corners (like a rasterised road centreline).
    classes = np.full((5, 5), 20)
    classes[0, 0] = 1
    for i in range(5):
        classes[4 - i, i] = 13
    vegetation, water = mask_of(classes, [1]), mask_of(classes, [13])
    beyond = np.add.outer(np.arange(5), np.arange(5)) > 4  # cells past the line

    sealed = surface_distance(vegetation, water, CELL, CAP)
    leaky = surface_distance(vegetation, water, CELL, CAP, block_corners=False)

    assert np.isinf(sealed[beyond]).all()
    assert np.isfinite(leaky[beyond]).all()
    # Cells on the vegetation side are unaffected.
    near = np.add.outer(np.arange(5), np.arange(5)) < 4
    np.testing.assert_array_equal(sealed[near], leaky[near])


def test_blocking_corners_changes_nothing_where_barriers_share_sides():
    # Water column with a gap: every barrier cell touches the next along a
    # side, so there is no corner to squeeze through.
    vegetation, water = mask_of(WATER_WITH_GAP, [1]), mask_of(WATER_WITH_GAP, [13])

    np.testing.assert_array_equal(
        surface_distance(vegetation, water, CELL, CAP, block_corners=True),
        surface_distance(vegetation, water, CELL, CAP, block_corners=False),
    )


def test_surface_distance_is_inf_beyond_the_cap_and_exact_up_to_it():
    classes = np.array([[1, 20, 20, 20, 20], [1, 20, 20, 20, 20]])

    surface = surface_distance(mask_of(classes, [1]), mask_of(classes, [13]), CELL, 50)

    # The cap is inclusive: 50 m is kept, 75 m is beyond it.
    np.testing.assert_array_equal(surface[0], [0, 25, 50, np.inf, np.inf])


def test_surface_distance_is_inf_everywhere_valid_when_there_is_no_target():
    classes = np.array([[20, 0], [20, 20]])

    surface = surface_distance(mask_of(classes, [1]), mask_of(classes, [13]), CELL, CAP)

    np.testing.assert_array_equal(surface, [[np.inf, np.nan], [np.inf, np.inf]])


def test_surface_distance_rejects_masks_on_different_grids():
    with pytest.raises(ValueError, match="same grid"):
        surface_distance(np.ones((2, 2), np.uint8), np.ones((3, 3), np.uint8), CELL, CAP)


def test_distances_helpers_keep_layer_names():
    masks = {"veg": mask_of(WATER_WITH_GAP, [1]), "built": mask_of(WATER_WITH_GAP, [20])}
    water = mask_of(WATER_WITH_GAP, [13])

    surface = surface_distances(masks, water, CELL, CAP)
    straight = straight_distances(masks, CELL)

    assert list(surface) == ["veg", "built"]
    assert list(straight) == ["veg", "built"]
    np.testing.assert_array_equal(surface["veg"], surface_distance(masks["veg"], water, CELL, CAP))


# ---- surface_nearest (2026-12-21): which target cell each cell is nearest ----

def test_surface_nearest_gives_the_same_distances_as_surface_distance():
    target, barrier = mask_of(WATER_WITH_GAP, [1]), mask_of(WATER_WITH_GAP, [13])
    distance, _ = surface_nearest(target, barrier, CELL, CAP)
    np.testing.assert_array_equal(distance, surface_distance(target, barrier, CELL, CAP))


def test_surface_nearest_gives_the_flat_index_of_the_nearest_target_cell():
    # Targets at the two ends of a row; each other cell points to the nearer.
    target = np.array([[1, 0, 0, 0, 0, 0, 1]], dtype=np.uint8)
    barrier = np.zeros_like(target)
    _, nearest = surface_nearest(target, barrier, CELL, CAP)

    assert nearest.dtype == np.int32
    assert nearest[0, :3].tolist() == [0, 0, 0]  # columns 0-2 are nearer the left target (index 0)
    assert nearest[0, 4:].tolist() == [6, 6, 6]  # columns 4-6 nearer the right one (index 6)
    assert nearest[0, 3] in (0, 6)  # a tie: either end, but one of them


def test_surface_nearest_follows_paths_around_barriers():
    # The right-hand target is nearer in a straight line but walled off by
    # water except via the bottom row, so the top-middle cell is reached from
    # the left target first.
    classes = np.array([
        [1, 20, 20, 13, 1],
        [20, 20, 20, 13, 20],
        [20, 20, 20, 20, 20],
    ])
    target, barrier = mask_of(classes, [1]), mask_of(classes, [13])
    _, nearest = surface_nearest(target, barrier, CELL, CAP)

    assert nearest[0, 2] == 0   # flat index of (0, 0)
    assert nearest[0, 4] == 4   # a target points to itself
    assert nearest[1, 4] == 4


def test_surface_nearest_is_minus_one_where_no_target_is_within_reach():
    target = np.array([[1, 0, 0, 0, 0]], dtype=np.uint8)
    target[0, 4] = ND
    barrier = np.zeros_like(target)
    barrier[0, 2] = 1
    _, nearest = surface_nearest(target, barrier, CELL, max_distance=CELL)

    assert nearest.tolist() == [[0, 0, -1, -1, -1]]  # barrier, beyond the cap, NoData
