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


def test_surface_distance_uses_the_8_direction_path_metric_and_cuts_barrier_corners():
    # Matches terra::gridDist on the same grid (checked 2026-12-14): the
    # centre is reached diagonally between two water cells touching at a
    # corner, and two across one up is 25 + 25 * sqrt(2), not hypot(50, 25).
    classes = np.array([[1, 13, 20], [13, 20, 20], [20, 20, 20]])

    surface = surface_distance(mask_of(classes, [1]), mask_of(classes, [13]), CELL, CAP)

    np.testing.assert_allclose(
        surface,
        [[0, np.inf, 2 * DIAG], [np.inf, DIAG, DIAG + CELL], [2 * DIAG, DIAG + CELL, 2 * DIAG]],
        rtol=1e-6,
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
