"""Masks from the LCM class raster: 1 where a cell's class is in a class set,
0 for other valid cells, MASK_NODATA (255) for NoData.

Port of class_mask() and class_masks() in R/neighbourhood.R. NoData is kept
distinct from "valid but not in the set" (decided 2026-12-01): otherwise
NoData, such as unmapped estuary strips, would read as non-vegetation land.
"""

import numpy as np

from ukrui import MASK_NODATA

# NoData value of the LCM class band (class codes run from 1).
LCM_NODATA = 0


def class_mask(class_raster: np.ndarray, class_codes: list[int], lcm_nodata: int = LCM_NODATA) -> np.ndarray:
    """uint8 mask of cells whose class is in class_codes (1), other valid
    cells (0) and NoData (255)."""
    mask = np.isin(class_raster, class_codes).astype(np.uint8)
    mask[class_raster == lcm_nodata] = MASK_NODATA
    return mask


def class_masks(class_raster: np.ndarray, class_sets: dict[str, list[int]]) -> dict[str, np.ndarray]:
    """One mask per named class set, e.g. the vegetation composites."""
    return {name: class_mask(class_raster, codes) for name, codes in class_sets.items()}


def base_masks(class_raster: np.ndarray, class_sets: dict) -> dict[str, np.ndarray]:
    """The built and barrier masks, named as in R's masks_base.tif.

    class_sets is the output of ukrui.config.neighbourhood_class_sets().
    """
    return {
        "built": class_mask(class_raster, class_sets["built"]),
        "barrier": class_mask(class_raster, class_sets["barrier"]),
    }
