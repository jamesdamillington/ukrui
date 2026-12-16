"""Candidate intermix definition for settlement cells (wiki: RUI definition).

A settlement cell is intermix when all three hold:
    1. it is within reach d of vegetation;
    2. vegetation share in the circular window is at least a minimum;
    3. edge ratio in the same window is at least a minimum.
The thresholds are swept, not settled. The label order (island and isolated
before intermix) is applied later, so these are candidates: some cells will
be taken by island or isolated.

A vegetation cell takes the sub-type of the nearest settlement cell within
the same reach d, the label order deciding only ties (decided 2026-12-16).
This is for surface fire only:
paths go around barriers. Ember attack crosses them and would need its own
rule. Slope (fire spreads faster uphill) is not considered.
"""

import numpy as np

from ukrui import MASK_NODATA
from ukrui.distances import surface_distance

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


def label_vegetation(
    settlement_labels: np.ndarray,
    settlement: np.ndarray,
    vegetation: np.ndarray,
    barrier: np.ndarray,
    cell_size: float,
    reach_m: float,
    **distance_options,
) -> np.ndarray:
    """Give vegetation within surface reach of settlement the sub-type of the
    nearest settlement cell.

    Args:
        settlement_labels: uint8 sub-type of each settlement cell, numbered
            1, 2, ... in label order; 0 = no sub-type. At equal distances
            the lowest number wins.
        settlement: uint8 settlement mask (1 / 0 / 255), for its NoData.
        vegetation, barrier: uint8 masks (1 / 0 / 255).
        cell_size, reach_m: metres.
        distance_options: nodata_barrier and block_corners, passed to
            surface_distance(); use the run's config values.

    Returns:
        uint8: the label on vegetation cells in reach, 0 elsewhere.
    """
    labels = np.zeros(settlement.shape, dtype=np.uint8)
    nearest = np.full(settlement.shape, np.inf, dtype=np.float32)
    for label in range(1, int(settlement_labels.max()) + 1):
        target = (settlement_labels == label).astype(np.uint8)
        target[settlement == MASK_NODATA] = MASK_NODATA
        distance = surface_distance(target, barrier, cell_size, reach_m, **distance_options)
        # 1 cm margin, so rounding in path lengths does not break a tie.
        closer = (distance <= reach_m) & (distance < nearest - 0.01)
        labels[closer] = label
        nearest[closer] = distance[closer]
    labels[vegetation != 1] = 0
    return labels
