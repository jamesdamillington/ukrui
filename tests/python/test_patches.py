"""Tests for src/ukrui/patches.py, mirroring tests/testthat/test-patches.R.

Grids are small; cells are 25 m (0.0625 ha). Masks: 1 = in set, 0 = other
valid cell, 255 = NoData.
"""

import numpy as np
import pytest

from ukrui import MASK_NODATA
from ukrui.patches import patch_area, patch_area_by_id, patch_ids

CELL_HA = 0.0625
ND = MASK_NODATA


def test_patch_ids_joins_diagonal_neighbours_with_8_directions_but_not_4():
    # Two cells touching only at a corner.
    mask = np.array([[1, 0], [0, 1]], dtype=np.uint8)

    _, n8 = patch_ids(mask)
    _, n4 = patch_ids(mask, directions=4)

    assert n8 == 1
    assert n4 == 2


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
