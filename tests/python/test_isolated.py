"""Tests for src/ukrui/isolated.py, on 100 m cells (1 ha each)."""

import numpy as np
import pytest

from ukrui.isolated import isolated_cells, settlement_isolation
from ukrui.patches import patch_ids


def landscape():
    """A 4 ha town at the left, a 9 ha town at the right, and a 1 ha and a
    2 ha hamlet between them."""
    built = np.zeros((5, 20), dtype=np.uint8)
    built[0:2, 0:2] = 1     # 4 ha, right-hand column 1
    built[0, 4] = 1         # 1 ha hamlet, 3 cells from the 4 ha town
    built[0, 10:12] = 1     # 2 ha hamlet, columns 10-11
    built[0:3, 17:20] = 1   # 9 ha town, left-hand column 17
    return patch_ids(built)[0]


def test_distance_is_from_the_nearest_cell_of_the_small_settlement_to_the_nearest_major_one():
    table = settlement_isolation(landscape(), 100, min_ha=1, small_ha=3, major_ha=[4, 9]).sort_values("col")

    assert table["area_ha"].tolist() == [1, 2]
    assert table["distance_to_4ha_m"].tolist() == [300, 600]    # 2 ha: column 11 to 17
    assert table["distance_to_9ha_m"].tolist() == [1300, 600]
    assert table["col"].tolist() == [4, 10.5]


def test_settlements_below_the_minimum_or_not_small_are_left_out():
    table = settlement_isolation(landscape(), 100, min_ha=2, small_ha=3, major_ha=[4])
    assert table["area_ha"].tolist() == [2]


def test_distance_is_infinite_without_a_major_settlement():
    table = settlement_isolation(landscape(), 100, min_ha=1, small_ha=3, major_ha=[50])
    assert np.isinf(table["distance_to_50ha_m"]).all()


def test_a_major_settlement_may_not_be_smaller_than_a_small_one():
    with pytest.raises(ValueError, match="at least small_ha"):
        settlement_isolation(landscape(), 100, min_ha=1, small_ha=5, major_ha=[4])


@pytest.mark.parametrize("distance_m, hamlets", [(500, [1, 2]), (600, [1]), (1300, [])])
def test_isolated_cells_are_small_settlements_beyond_the_distance_from_a_town(distance_m, hamlets):
    # Town = 9 ha: the 1 ha hamlet is 1,300 m away and the 2 ha hamlet 600 m.
    ids = landscape()
    found = isolated_cells(ids, 100, min_ha=1, max_ha=3, town_ha=9, distance_m=distance_m)

    sizes = [int(found[:, 4].sum()), int(found[:, 10:12].sum())]
    assert [size for size in sizes if size] == hamlets
    assert found.sum() == sum(hamlets)  # towns and empty land are never isolated
