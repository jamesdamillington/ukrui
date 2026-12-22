"""Tests for src/ukrui/focal.py, mirroring the focal share tests in
tests/testthat/test-neighbourhood.R (same grid, same hand-computed values)."""

import numpy as np
import pytest

from ukrui import MASK_NODATA
from ukrui.focal import (
    focal_share,
    focal_shares,
    focal_valid_fraction,
    focal_valid_fractions,
    disk,
    focal_window,
)

CELL = 25.0
ND = MASK_NODATA

# Vegetation mask (1 = vegetation, 0 = other valid cell incl. water, 255 =
# NoData), 4 rows x 3 columns. With r = 25 m the circular window is a cross:
# the cell and its four rook neighbours (diagonals are 35 m away).
MASK = np.array([
    [1, 0, 0],
    [1, ND, 0],
    [1, 0, 0],
    [1, 1, 0],
], dtype=np.uint8)


def test_disk_keeps_cells_whose_centres_are_within_the_radius():
    assert disk(0).tolist() == [[True]]           # the centre cell only
    assert disk(1).sum() == 5                     # centre + 4 rook neighbours (corners at sqrt(2) > 1)
    assert disk(1.5).sum() == 9                   # corners at sqrt(2) <= 1.5: the full 3 x 3
    assert disk(2).sum() == 13                    # 9 + 4 cells two steps along the axes; (1, 2) at sqrt(5) > 2
    assert disk(2.5).shape == (5, 5)              # 2 floor(r) + 1 cells square


def test_focal_window_is_a_circle_of_cells_whose_centres_are_within_the_radius():
    np.testing.assert_array_equal(focal_window(25, CELL), [[0, 1, 0], [1, 1, 1], [0, 1, 0]])


@pytest.mark.parametrize("radius, cells", [(100, 49), (250, 317), (500, 1257)])
def test_focal_window_matches_terra_focalmat_cell_counts(radius, cells):
    # terra::focalMat(r, radius, "circle") at 25 m, checked 2026-12-14.
    assert focal_window(radius, CELL).sum() == cells


def test_focal_share_leaves_nodata_and_cells_beyond_the_edge_out_of_the_denominator():
    share = focal_share(MASK, focal_window(25, CELL))

    # e.g. top-left: itself (1), right (0) and below (1) are valid; up and
    # left are beyond the edge, so 2/3. Row 3, column 2: up is NoData, so 2 of 4.
    np.testing.assert_allclose(share, [
        [2 / 3, 1 / 3, 0],
        [1, np.nan, 0],
        [3 / 4, 1 / 2, 0],
        [1, 1 / 2, 1 / 3],
    ], rtol=1e-6)


def test_focal_valid_fraction_is_the_valid_share_of_the_full_window_nan_on_nodata():
    fraction = focal_valid_fraction(MASK, focal_window(25, CELL))

    np.testing.assert_allclose(fraction, np.array([
        [3, 3, 3],
        [3, np.nan, 3],
        [4, 4, 4],
        [3, 4, 3],
    ]) / 5, rtol=1e-6)


def test_focal_share_matches_a_direct_window_sum_on_a_random_grid():
    # Guards the running-total method against off-by-one errors at edges.
    rng = np.random.default_rng(1)
    mask = rng.choice(np.array([0, 1, ND], dtype=np.uint8), size=(30, 40), p=[0.5, 0.4, 0.1])
    window = focal_window(100, CELL)
    r = window.shape[0] // 2
    padded_set = np.pad(mask == 1, r)
    padded_valid = np.pad(mask != ND, r)
    expected = np.full(mask.shape, np.nan)
    for y in range(mask.shape[0]):
        for x in range(mask.shape[1]):
            if mask[y, x] != ND:
                in_set = padded_set[y:y + 2 * r + 1, x:x + 2 * r + 1][window].sum()
                valid = padded_valid[y:y + 2 * r + 1, x:x + 2 * r + 1][window].sum()
                expected[y, x] = in_set / valid

    np.testing.assert_allclose(focal_share(mask, window), expected, rtol=1e-6)


def test_focal_shares_gives_one_layer_per_mask_and_radius_matching_focal_share():
    other = np.where(MASK == ND, ND, 1 - MASK).astype(np.uint8)  # same NoData, complementary set
    shares = focal_shares({"veg_a": MASK, "veg_b": other}, [25, 50], CELL)

    assert list(shares) == ["veg_a__r25m", "veg_b__r25m", "veg_a__r50m", "veg_b__r50m"]
    np.testing.assert_array_equal(shares["veg_a__r50m"], focal_share(MASK, focal_window(50, CELL)))
    # Complementary sets share the same valid cells, so their shares sum to 1.
    np.testing.assert_allclose(
        shares["veg_a__r25m"] + shares["veg_b__r25m"], np.where(MASK == ND, np.nan, 1), rtol=1e-6
    )


def test_focal_valid_fractions_gives_one_layer_per_radius():
    assert list(focal_valid_fractions(MASK, [25, 50], CELL)) == ["r25m", "r50m"]
