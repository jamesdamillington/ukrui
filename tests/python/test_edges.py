"""Tests for src/ukrui/edges.py.

Settlement masks: 1 = settlement, 0 = other valid cell, 255 = NoData.
Patch area: ha on vegetation patch cells, NaN elsewhere.
"""

import numpy as np
import pytest

from ukrui import MASK_NODATA
from ukrui.edges import urban_edge

ND = MASK_NODATA
N = np.nan


def test_counts_vegetation_sides_and_takes_the_largest_touching_patch():
    # Settlement in the middle column; a 0.5 ha patch to its left, a 20 ha
    # patch to its right, other land (0) above.
    settlement = np.array([
        [0, 0, 0],
        [0, 1, 0],
        [0, 1, 0],
    ], dtype=np.uint8)
    area = np.array([
        [N, N, N],
        [0.5, N, 20.0],
        [0.5, N, N],
    ], dtype=np.float32)

    sides, largest = urban_edge(settlement, area)

    np.testing.assert_array_equal(sides, [[0, 0, 0], [0, 2, 0], [0, 1, 0]])
    np.testing.assert_array_equal(largest, [[N, N, N], [N, 20.0, N], [N, 0.5, N]])
    assert sides.dtype == np.uint8 and largest.dtype == np.float32


def test_diagonal_contact_and_other_land_are_not_edges():
    settlement = np.array([[1, 0], [0, 0]], dtype=np.uint8)
    area = np.array([[N, N], [N, 3.0]], dtype=np.float32)  # vegetation only diagonally

    sides, largest = urban_edge(settlement, area)

    assert sides[0, 0] == 0
    assert np.isnan(largest[0, 0])


def test_raster_edge_and_nodata_sides_are_not_edges_and_nodata_stays_nodata():
    # Corner settlement cell: two sides beyond the raster, one on NoData,
    # one on vegetation.
    settlement = np.array([[1, ND], [0, 0]], dtype=np.uint8)
    area = np.array([[N, N], [7.0, N]], dtype=np.float32)

    sides, largest = urban_edge(settlement, area)

    np.testing.assert_array_equal(sides, [[1, ND], [0, 0]])
    assert largest[0, 0] == 7.0


def test_a_cell_surrounded_by_vegetation_has_four_sides():
    settlement = np.zeros((3, 3), dtype=np.uint8)
    settlement[1, 1] = 1
    area = np.full((3, 3), 2.0, dtype=np.float32)
    area[1, 1] = N

    sides, largest = urban_edge(settlement, area)

    assert sides[1, 1] == 4
    assert largest[1, 1] == 2.0
    assert sides.sum() == 4  # vegetation cells carry no sides


def test_rejects_overlapping_masks_and_different_grids():
    settlement = np.array([[1, 0]], dtype=np.uint8)
    with pytest.raises(ValueError, match="overlap"):
        urban_edge(settlement, np.array([[1.0, N]], dtype=np.float32))
    with pytest.raises(ValueError, match="same grid"):
        urban_edge(settlement, np.full((2, 2), N, dtype=np.float32))
