"""Tests for src/ukrui/edges.py.

Settlement masks: 1 = settlement, 0 = other valid cell, 255 = NoData.
Patch area: ha on vegetation patch cells, NaN elsewhere.
Patch ids: int32 vegetation patch id on patch cells, 0 elsewhere.
"""

import numpy as np
import pytest

from ukrui import MASK_NODATA
from ukrui.edges import touching_patch_id, urban_edge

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


def test_touching_patch_id_is_the_largest_touching_patch():
    # As in the first test: patch 1 (0.5 ha) on the left, patch 2 (20 ha)
    # on the right. The upper settlement cell touches both and takes patch
    # 2, the lower one only patch 1; other cells are 0.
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
    ids = np.array([
        [0, 0, 0],
        [1, 0, 2],
        [1, 0, 0],
    ], dtype=np.int32)

    touching = touching_patch_id(settlement, area, ids)

    np.testing.assert_array_equal(touching, [[0, 0, 0], [0, 2, 0], [0, 1, 0]])
    assert touching.dtype == np.int32


def test_touching_patch_id_agrees_with_the_largest_patch_area():
    # Random layout: wherever a settlement cell has a vegetation side, the
    # area of the patch whose id it stores is the largest touching area.
    rng = np.random.default_rng(1)
    kind = rng.integers(0, 3, size=(30, 30))  # 0 other, 1 settlement, 2 vegetation
    settlement = (kind == 1).astype(np.uint8)
    ids = np.where(kind == 2, rng.integers(1, 6, size=kind.shape), 0).astype(np.int32)
    area_by_id = np.array([N, 1.0, 2.5, 4.0, 8.0, 16.0], dtype=np.float32)
    area = area_by_id[ids]

    _, largest = urban_edge(settlement, area)
    touching = touching_patch_id(settlement, area, ids)

    has_edge = ~np.isnan(largest)
    np.testing.assert_array_equal(area_by_id[touching[has_edge]], largest[has_edge])
    assert np.all(touching[~has_edge] == 0)


def test_touching_patch_id_breaks_ties_by_the_smaller_id():
    # Two different patches of equal area on either side.
    settlement = np.array([[0, 1, 0]], dtype=np.uint8)
    area = np.array([[3.0, N, 3.0]], dtype=np.float32)
    ids = np.array([[7, 0, 4]], dtype=np.int32)

    assert touching_patch_id(settlement, area, ids)[0, 1] == 4


def test_touching_patch_id_ignores_nodata_and_diagonals_and_checks_inputs():
    settlement = np.array([[1, ND], [0, 0]], dtype=np.uint8)
    area = np.array([[N, N], [N, 3.0]], dtype=np.float32)  # vegetation only diagonally
    ids = np.array([[0, 0], [0, 5]], dtype=np.int32)

    touching = touching_patch_id(settlement, area, ids)

    np.testing.assert_array_equal(touching, [[0, 0], [0, 0]])
    with pytest.raises(ValueError, match="same grid"):
        touching_patch_id(settlement, area, np.zeros((3, 3), dtype=np.int32))
    with pytest.raises(ValueError, match="patch cells"):
        touching_patch_id(settlement, area, np.array([[0, 0], [5, 5]], dtype=np.int32))
