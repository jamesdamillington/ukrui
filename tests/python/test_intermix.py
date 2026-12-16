"""Tests for src/ukrui/intermix.py."""

import numpy as np
import pytest

from ukrui.intermix import intermix_levels


def levels(settlement=1, distance=25, share=0.6, ratio=1.0):
    """Level of a single cell; by default in reach with enough vegetation."""
    return intermix_levels(
        np.array([[settlement]], np.uint8), np.array([[distance]], np.float32),
        np.array([[share]], np.float32), np.array([[ratio]], np.float32),
        reach_m=100, share_min=0.5, ratio_mins=[1.5, 2, 3],
    )[0, 0]


@pytest.mark.parametrize("ratio, expected", [(0, 2), (1.49, 2), (1.5, 3), (2, 4), (2.9, 4), (3, 5), (9, 5)])
def test_the_level_counts_the_ratio_thresholds_met(ratio, expected):
    assert levels(ratio=ratio) == expected


def test_reach_and_share_thresholds_are_inclusive():
    assert levels(distance=100) == 2
    assert levels(distance=125) == 0
    assert levels(share=0.5) == 2
    assert levels(share=0.49, ratio=9) == 1


def test_only_settlement_cells_in_reach_are_considered():
    assert levels(settlement=0) == 0
    assert levels(settlement=255, share=np.nan, ratio=np.nan) == 0
    assert levels(distance=np.inf) == 0


def test_ratio_thresholds_must_increase():
    cell = np.ones((1, 1))
    with pytest.raises(ValueError, match="increasing"):
        intermix_levels(cell, cell, cell, cell, 100, 0.5, [2, 1.5])
