"""Tests for src/ukrui/isolated.py, on 100 m cells (1 ha each)."""

import numpy as np
import pytest

from ukrui.isolated import isolated_by_rule, isolated_cells, isolation_layers, settlement_isolation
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


def test_a_settlement_near_a_smaller_place_is_not_isolated_under_the_extra_condition():
    # Both hamlets are over 500 m from the 9 ha town, but the 1 ha hamlet is
    # 300 m from the 4 ha village (and the 2 ha hamlet 900 m or more).
    rule = {"min_ha": 1, "max_ha": 3, "town_ha": 9, "distance_m": 500, "nearby_ha": 4}
    ids = landscape()

    assert isolated_cells(ids, 100, **rule, nearby_m=301)[:, 4].sum() == 0
    assert isolated_cells(ids, 100, **rule, nearby_m=300)[:, 4].sum() == 1  # must be less than
    assert isolated_cells(ids, 100, **rule, nearby_m=301)[:, 10:12].sum() == 2
    with pytest.raises(ValueError, match="both"):
        isolated_cells(ids, 100, **rule)


def test_the_config_rule_applies_the_extra_condition_only_when_asked():
    rule = {"max_settlement_ha": 3, "default_town_min_ha": 9, "default_distance_m": 500,
            "nearby_settlement": {"min_ha": 4, "distance_m": 400, "use_by_default": False}}
    ids = landscape()

    assert isolated_by_rule(ids, 100, 1, rule).sum() == 3
    assert isolated_by_rule(ids, 100, 1, rule, use_nearby=True).sum() == 2


def test_isolation_layers_put_each_small_settlement_s_distance_on_its_cells():
    ids = landscape()
    layers = isolation_layers(ids, 100, min_ha=1, small_ha=3, town_ha=[4, 9])

    assert list(layers) == ["town_4ha", "town_9ha"]
    to_9 = layers["town_9ha"]
    assert to_9.dtype == np.float32
    assert to_9[0, 4] == 1300                       # 1 ha hamlet
    assert (to_9[0, 10:12] == 600).all()            # both cells of the 2 ha hamlet
    assert np.isnan(to_9[0, 0]) and np.isnan(to_9[0, 17]) and np.isnan(to_9[4, 4])  # towns, open land


def test_isolation_layers_give_the_same_cells_as_isolated_cells():
    ids = landscape()
    distance = isolation_layers(ids, 100, min_ha=1, small_ha=3, town_ha=[9])["town_9ha"]
    expected = isolated_cells(ids, 100, min_ha=1, max_ha=3, town_ha=9, distance_m=500)

    np.testing.assert_array_equal(distance > 500, expected)  # NaN compares False
