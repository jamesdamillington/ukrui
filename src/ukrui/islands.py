"""Interface island rule, applied to the island tables of the enclosure step.

The enclosure step (ukrui.pipeline.enclosure_step) writes, per vegetation
patch, its perimeter sides by what lies beyond them
(vegetation_patch_sides.csv) and, for sides that look across a major road
onto another vegetation patch, which patch they see
(vegetation_patch_road_pairs.csv). This module turns those counts into
islands for one parameter set (wiki RUI definition, enclosure and island
floor).

Groups across roads (tried 2026-12-18): patches linked by sides that face
each other across a major road, directly or through a chain of such links,
form a group. A patch is an island if it passes the island test on its own
(its road_vegetation sides counted as open land) or if its group does; the
group is tested as one patch, with the road sides between its members left
out and its area the sum of theirs. So a park cut in two by a road
(Osterley, Crossness) is judged whole, while a strip between a town and a
bypass with countryside across the road joins the countryside's group,
which is too big and not enclosed. Earlier two-pass rules (a side counts as
enclosing if the patch across the road is an island on its own) could not
tell these apart: two strips facing each other look the same as a park cut
in two.
"""

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def _passes(enclosing, open_sides, barrier, area_ha, enclosure_min, floor_min, max_ha) -> pd.Series:
    """Island test: enclosure = enclosing / (enclosing + open sides) at least
    enclosure_min, floor = enclosing / all sides at least floor_min, area at
    most max_ha. Units with no counted side (only barrier/NoData) fail."""
    counted = enclosing + open_sides
    enclosure = enclosing / counted.where(counted > 0)
    floor = enclosing / (counted + barrier).where(counted + barrier > 0)
    return (enclosure >= enclosure_min) & (floor >= floor_min) & (area_ha <= max_ha)


def island_patch_ids(
    sides: pd.DataFrame, road_pairs: pd.DataFrame | None, composite: str, settlement_ha: float,
    enclosure_min: float, floor_min: float, max_ha: float,
) -> np.ndarray:
    """Ids of the vegetation patches of one composite that are interface islands.

    The island test: enclosure (settlement sides / settlement, small built,
    other land and open road sides; water, NoData and raster-edge sides left
    out) at least enclosure_min, floor (settlement sides / all sides) at
    least floor_min, and area at most max_ha. Built land under the enclosing
    settlement size counts as open land. A patch is an island if it passes
    on its own or if its group of patches joined across roads passes.

    Args:
        sides: island table (composite, min_settlement_ha, patch_id,
            area_ha, settlement_sides, minor_built_sides, other_sides,
            road_vegetation_sides, barrier_sides). Tables without
            minor_built_sides or road_vegetation_sides (older runs) count
            them as 0.
        road_pairs: road pair table (composite, min_settlement_ha,
            patch_id, across_patch_id, sides), or None for no groups.
        composite: vegetation composite.
        settlement_ha: enclosing settlement size (island_min_settlement_ha).
        enclosure_min, floor_min, max_ha: the island parameters.

    Returns:
        Sorted int64 array of island patch ids.
    """
    table = sides[(sides.composite == composite) & (sides.min_settlement_ha == settlement_ha)].set_index("patch_id")
    zero = pd.Series(0, index=table.index)
    table = table.assign(minor_built_sides=table.get("minor_built_sides", zero),
                         road_vegetation_sides=table.get("road_vegetation_sides", zero))
    params = dict(enclosure_min=enclosure_min, floor_min=floor_min, max_ha=max_ha)

    # On its own: road sides onto other vegetation count as open land.
    own_open = table.minor_built_sides + table.other_sides + table.road_vegetation_sides
    on_own = _passes(table.settlement_sides, own_open, table.barrier_sides, table.area_ha, **params)
    pairs = None if road_pairs is None else road_pairs[
        (road_pairs.composite == composite) & (road_pairs.min_settlement_ha == settlement_ha)]
    if pairs is None or pairs.empty:
        return np.sort(table.index[on_own].to_numpy())

    # Groups: connected components of the graph of road pairs. Every
    # road_vegetation side faces another patch, so within a group they are
    # all internal and drop out of the group's sides.
    n = int(max(table.index.max(), pairs.patch_id.max(), pairs.across_patch_id.max())) + 1
    graph = coo_matrix((np.ones(len(pairs)), (pairs.patch_id, pairs.across_patch_id)), shape=(n, n))
    _, labels = connected_components(graph, directed=False)
    group = pd.Series(labels[table.index], index=table.index)
    totals = table.groupby(group)[["area_ha", "settlement_sides", "minor_built_sides", "other_sides",
                                   "barrier_sides"]].sum()
    group_passes = _passes(totals.settlement_sides, totals.minor_built_sides + totals.other_sides,
                           totals.barrier_sides, totals.area_ha, **params)
    in_island_group = group.map(group_passes).fillna(False).astype(bool)
    return np.sort(table.index[on_own | in_island_group].to_numpy())


def island_set_name(enclosure_min: float, floor_min: float, max_ha: float) -> str:
    """Name of one island parameter set in layer and column names, e.g.
    "enc0.75_floor0_max2000ha"."""
    return f"enc{enclosure_min:g}_floor{floor_min:g}_max{max_ha:g}ha"
