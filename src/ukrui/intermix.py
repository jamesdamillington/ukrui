"""Candidate intermix definition for settlement cells (wiki: RUI definition).

A settlement cell is intermix when all three hold:
    1. it is within reach d of vegetation;
    2. vegetation share in the circular window is at least a minimum;
    3. edge ratio in the same window is at least a minimum.
The thresholds are swept, not settled. The label order (island and isolated
before intermix) is applied later, so these are candidates: some cells will
be taken by island or isolated.
"""

import numpy as np

NOT_CONSIDERED = 0  # not settlement, NoData, or beyond reach d
LOW_SHARE = 1       # in reach, but too little vegetation in the window


def intermix_levels(
    settlement: np.ndarray,
    distance: np.ndarray,
    share: np.ndarray,
    ratio: np.ndarray,
    reach_m: float,
    share_min: float,
    ratio_mins: list[float],
) -> np.ndarray:
    """How strict an edge ratio threshold each settlement cell passes.

    Args:
        settlement: uint8 settlement mask (1 / 0 / 255).
        distance: surface distance to vegetation in metres.
        share: vegetation share (0-1) in the window.
        ratio: edge ratio in the same window.
        reach_m, share_min: thresholds for conditions 1 and 2.
        ratio_mins: increasing candidate thresholds for condition 3.

    Returns:
        uint8: 0 not considered; 1 share too low; 2 share met but ratio below
        ratio_mins[0]; 3 ratio_mins[0] met, 4 ratio_mins[1] met, and so on.
        Intermix under ratio_mins[i] is therefore every cell >= 3 + i. Which
        cells are 0 does not depend on the window radius.
    """
    if list(ratio_mins) != sorted(ratio_mins):
        raise ValueError("ratio_mins must be increasing.")
    in_reach = (settlement == 1) & (distance <= reach_m)
    # digitize gives how many thresholds are met (x >= threshold).
    levels = np.where(share >= share_min, 2 + np.digitize(ratio, ratio_mins), LOW_SHARE)
    return np.where(in_reach, levels, NOT_CONSIDERED).astype(np.uint8)
