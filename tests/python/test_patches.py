"""Tests for src/ukrui/patches.py, mirroring tests/testthat/test-patches.R.

Grids are small; cells are 25 m (0.0625 ha). Masks: 1 = in set, 0 = other
valid cell, 255 = NoData. Settlement tests are in test_settlements.py and
enclosure tests in test_islands.py (moved 2026-12-22 with the code).
"""

import numpy as np
import pytest

from ukrui import MASK_NODATA
from ukrui.masks import class_mask
from ukrui.patches import patch_area, patch_area_by_id, patch_class_shares, patch_ids

CELL_HA = 0.0625
ND = MASK_NODATA


def mask_of(classes, codes):
    """Mask from a small LCM class grid given as nested lists (0 = NoData)."""
    return class_mask(np.asarray(classes), codes)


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

