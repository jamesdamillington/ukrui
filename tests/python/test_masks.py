"""Tests for src/ukrui/masks.py, mirroring the class_mask tests in
tests/testthat/test-neighbourhood.R."""

import numpy as np

from ukrui import MASK_NODATA
from ukrui.masks import base_masks, class_mask, class_masks

ND = MASK_NODATA

# The R helper make_test_class_raster(): LCM classes, 0 = NoData.
CLASSES = np.array([
    [1, 1, 20, 20],
    [1, 1, 20, 20],
    [4, 4, 21, 0],
    [4, 4, 21, 0],
], dtype=np.uint8)


def test_class_mask_gives_1_for_listed_classes_0_for_others_255_for_nodata():
    mask = class_mask(CLASSES, [20, 21])

    assert mask.dtype == np.uint8
    np.testing.assert_array_equal(mask, [
        [0, 0, 1, 1],
        [0, 0, 1, 1],
        [0, 0, 1, ND],
        [0, 0, 1, ND],
    ])


def test_class_masks_gives_one_named_mask_per_class_set():
    masks = class_masks(CLASSES, {"woodland": [1], "grass": [4]})

    assert list(masks) == ["woodland", "grass"]
    np.testing.assert_array_equal(masks["grass"], class_mask(CLASSES, [4]))


def test_base_masks_are_named_built_and_barrier():
    masks = base_masks(CLASSES, {"built": [20, 21], "barrier": [13, 14]})

    assert list(masks) == ["built", "barrier"]
    assert (masks["barrier"][CLASSES != 0] == 0).all()
