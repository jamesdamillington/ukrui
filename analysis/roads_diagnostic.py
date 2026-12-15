"""Diagnostic: separating roads between settlements from roads within them.

LCM maps much of the major road network as built land (20/21), so road
sections that pass the minimum settlement size become settlement, giving
false urban edge, and roads join separate towns into one patch (QGIS check
of london_se_rui_2022, 2026-12-13). The aim (James, 2026-12-15) is to label
built road cells *between* settlements as road, not settlement, while road
cells *within* a settlement stay part of it, so roads never split a town
(settlement size matters to several candidate rules).

A first version masked every major road cell out of built land; that split
nearly all of London (2026-12-15), so it was replaced by this one, which
compares rules for deciding which built road cells are within a settlement:

    adjacent    road cells touching (8 neighbours, or within the footprint
                half width) non-road built land. Never reaches across
                vegetation, so wedges of vegetation reaching into a town
                (intermix) are left alone.
    closing_<r> road cells inside a morphological closing of non-road built
                land with a disc of radius r: gaps narrower than about 2r
                with built land on both sides. A road crossing a narrow
                vegetation wedge counts as within, which may join the town
                across the wedge.
    closing_<r>_holes_road, closing_<r>_holes_all
                closing, then hole-filling (decided 2026-12-15): road cells
                in a hole in the settlements (a group of non-settlement
                cells not connected, through rook neighbours, to the rest of
                the raster) stay settlement. "road": only holes made
                entirely of road cells; "all": any hole, e.g. a junction
                around a grass island, but also a road through a park
                enclosed by town. Large urban junctions motivated it.
    bua         road cells inside an ONS Built Up Area 2022 polygon (a cell
                counts if its centre is inside). BUAs are at least 20 ha, on a
                25 m grid; the 2011 rules counted roads with built land on one
                or both sides, or linking sites under 200 m apart, as built-up.

Road footprint: built cells whose centre lies within footprint_half_width_m
of a selected centreline (OS gives no widths). Tunnels are dropped. Only the
footprint's built cells are relabelled; road barriers to surface spread are
a separate question (1-cell lines, not this footprint).

From the project root, in the ukrui env:

    python analysis/roads_diagnostic.py [--run london_se_rui_2022]
        [--footprint-half-width-m 12.5] [--closing-radius-m 50 100]
        [--fate-min-ha 0.4 5]

Writes to <derived_dir>/<run>/roads_diagnostic/hw<w>m/ (gitignored), one
folder per footprint half width:
    roads_by_category.csv  built road cells within / between per rule,
                           by OS class x formOfWay
    settlements.csv        per rule and minimum size: settlement counts and
                           areas, largest settlement, vanished and split
    fate_<rule>_<min>ha.tif  settlement fate per cell (FATE_CODES), for
                           each --fate-min-ha
    patches_<rule>_<min>ha.fgb   for each --shape-rule and --fate-min-ha:
                           settlements after relabelling that touch the road
                           footprint, with shape metrics (patch_shapes()), to
                           find ribbons of road-side built land LCM maps
                           beyond the footprint
"""

import argparse
from pathlib import Path

import ukrui  # noqa: F401  (sets PROJ_DATA before pyogrio is used)

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
from rasterio import features
from scipy import ndimage
from shapely.geometry import shape

from ukrui.config import load_run_config
from ukrui.io import read_bands, write_bands
from ukrui.patches import patch_area_by_id, patch_ids

ROADS_DIR = Path("data/infrastructure/oproad_essh_gb/data")
BUA_PATH = Path("data/Boundaries/BUA_2022_GB/BUA_2022_GB.shp")

# Road types treated, as a first guess: all motorway, and A roads that are
# dual carriageway or slip roads. Single-carriageway A roads are left as
# LCM maps them for now.
SELECTED = {
    "Motorway": None,  # None = every formOfWay
    "A Road": {"Collapsed Dual Carriageway", "Dual Carriageway", "Slip Road"},
}

FATE_CODES = {
    1: "settlement, before and after (largest piece of its old settlement)",
    2: "between-settlement road: was settlement, now road",
    3: "lost: not road, but its patch fell below the minimum size",
    4: "detached: a smaller piece of a settlement that split",
    5: "within-settlement road: road cell kept as settlement",
}


def read_roads(bounds: tuple[float, float, float, float]):
    """Selected road centrelines within bounds (EPSG:27700), tunnels dropped."""
    where = "class IN ({})".format(", ".join(f"'{c}'" for c in SELECTED))
    parts = [
        pyogrio.read_dataframe(path, columns=["class", "formOfWay", "structure"], bbox=bounds, where=where)
        for path in sorted(ROADS_DIR.glob("*_RoadLink.shp"))
    ]
    roads = pd.concat([p for p in parts if len(p)], ignore_index=True)
    roads = roads[roads["structure"].isna()].drop(columns="structure")
    keep = [SELECTED[c] is None or f in SELECTED[c] for c, f in zip(roads["class"], roads["formOfWay"])]
    return roads[keep].reset_index(drop=True)


def rasterise_footprint(roads, grid, half_width_m: float) -> tuple[np.ndarray, pd.DataFrame]:
    """uint8 road category codes (0 = no road) for cells whose centre lies
    within half_width_m of a centreline, and the code table. Motorway codes
    come last so they win where roads overlap."""
    cats = (roads[["class", "formOfWay"]].drop_duplicates()
            .sort_values(["class", "formOfWay"], ascending=[True, True]).reset_index(drop=True))
    cats["code"] = np.arange(1, len(cats) + 1, dtype=np.uint8)  # "A Road" sorts before "Motorway"
    coded = roads.merge(cats, on=["class", "formOfWay"]).sort_values("code")
    road = features.rasterize(zip(coded.geometry.buffer(half_width_m), coded["code"]),
                              out_shape=(grid.height, grid.width), transform=grid.transform,
                              fill=0, dtype=np.uint8, all_touched=False)
    return road, cats


def disc(radius_cells: float) -> np.ndarray:
    """Boolean disc structuring element of the given radius in cells."""
    r = int(np.floor(radius_cells))
    y, x = np.ogrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= radius_cells * radius_cells


def within_adjacent(nonroad_built: np.ndarray, road_built: np.ndarray, reach_cells: int) -> np.ndarray:
    """Road cells within reach_cells steps (8 neighbours) of non-road built."""
    near = ndimage.binary_dilation(nonroad_built, structure=np.ones((3, 3), bool), iterations=reach_cells)
    return road_built & near


def within_closing(nonroad_built: np.ndarray, road_built: np.ndarray, radius_cells: float) -> np.ndarray:
    """Road cells inside the closing of non-road built land by a disc."""
    # Pad so the closing does not treat the raster edge as built land.
    pad = int(np.ceil(radius_cells)) + 1
    closed = ndimage.binary_closing(np.pad(nonroad_built, pad), structure=disc(radius_cells))[pad:-pad, pad:-pad]
    return road_built & closed


def fill_road_holes(new_built: np.ndarray, road_between: np.ndarray, road_only: bool) -> np.ndarray:
    """Between-road cells lying in holes of the settlement land new_built.

    A hole is a group of non-settlement cells joined through rook (4)
    neighbours, the complement of settlement's 8-neighbour patches, that
    does not reach the raster edge. With road_only, a hole counts only if
    every cell in it is a between-road cell.
    """
    filled = ndimage.binary_fill_holes(new_built)
    hole = filled & ~new_built
    if not road_only:
        return road_between & hole
    ids, n = ndimage.label(hole)  # default structure: rook neighbours
    cells = np.bincount(ids.ravel(), minlength=n + 1)
    road_cells = np.bincount(ids[road_between], minlength=n + 1)
    all_road = (cells == road_cells) & (cells > 0)
    all_road[0] = False
    return road_between & all_road[ids]


def within_bua(road_built: np.ndarray, grid, bounds) -> np.ndarray:
    """Road cells whose centre lies inside an ONS Built Up Area polygon."""
    bua = pyogrio.read_dataframe(BUA_PATH, columns=[], bbox=bounds)
    inside = features.rasterize(((g, 1) for g in bua.geometry), out_shape=(grid.height, grid.width),
                                transform=grid.transform, fill=0, dtype=np.uint8, all_touched=False)
    return road_built & (inside == 1)


def settlements(mask: np.ndarray, min_ha: float, cell_area_ha: float) -> tuple[np.ndarray, np.ndarray]:
    """Patch ids of settlements of at least min_ha (0 elsewhere), and the
    area of each id."""
    ids, n = patch_ids(mask.astype(np.uint8))
    area = patch_area_by_id(ids, n, cell_area_ha)
    keep = area >= min_ha
    keep[0] = False
    return np.where(keep[ids], ids, 0), area


def compare_settlements(built: np.ndarray, new_built: np.ndarray, road_between: np.ndarray,
                        road_within: np.ndarray, min_ha: float, cell_area_ha: float):
    """Settlements of at least min_ha on LCM built land (before) and on the
    relabelled built land (after). Returns a one-row summary and a fate
    raster (FATE_CODES)."""
    before, area_before = settlements(built, min_ha, cell_area_ha)
    after, area_after = settlements(new_built, min_ha, cell_area_ha)

    # For each before-settlement, its after-pieces and which is largest.
    both = (before > 0) & (after > 0)
    pairs = np.unique(np.stack([before[both], after[both]]), axis=1)
    pieces = np.bincount(pairs[0], minlength=len(area_before))
    piece_area = area_after[pairs[1]]
    order = np.lexsort((-piece_area, pairs[0]))  # by before id, largest piece first
    first = np.r_[True, pairs[0][order][1:] != pairs[0][order][:-1]]
    largest = np.zeros(len(area_before), np.int64)
    largest[pairs[0][order][first]] = pairs[1][order][first]

    fate = np.zeros(built.shape, np.uint8)
    fate[both] = 4
    fate[both & (after == largest[before])] = 1
    fate[(before > 0) & road_between] = 2
    fate[(before > 0) & ~road_between & (after == 0)] = 3
    fate[(after > 0) & road_within] = 5

    cells = lambda *codes: int(np.isin(fate, codes).sum())
    split = pieces > 1
    summary = {
        "min_settlement_ha": min_ha,
        "settlements_before": int((area_before >= min_ha)[1:].sum()),
        "settlements_after": int((area_after >= min_ha)[1:].sum()),
        "vanished": int(((area_before >= min_ha) & (pieces == 0))[1:].sum()),
        "split": int(split.sum()),
        "split_ha": float(np.isin(before, np.flatnonzero(split)).sum() * cell_area_ha),
        "detached_ha": cells(4) * cell_area_ha,
        "largest_before_ha": float(area_before[1:].max()),
        "largest_after_ha": float(area_after[1:].max()),
        "road_between_ha": cells(2) * cell_area_ha,
        "lost_ha_not_road": cells(3) * cell_area_ha,
    }
    return summary, fate


def patch_shapes(after: np.ndarray, road: np.ndarray, fate: np.ndarray, centre_m: np.ndarray, grid,
                 near_m: float = 50.0, centre_bands_m: tuple = (50, 75, 100)):
    """Shape metrics of each settlement in `after` (patch ids, 0 elsewhere)
    that touches the road footprint (8 neighbours), as polygons.

    Metrics, all independent of patch size except area:
        area_ha
        shape_index      perimeter / (4 sqrt(cells)), in cell sides: 1 for a
                         square, ~0.5 sqrt(length) for a one-cell ribbon.
                         Unlike perimeter:area, it does not rise just
                         because a patch is small.
        elongation       sqrt of the ratio of the larger to the smaller
                         eigenvalue of the cells' coordinate covariance:
                         ~1 for a compact patch, ~length/width for a ribbon.
        share_near_road  share of cells within near_m of the footprint.
        share_within_<d>m  share of cells within d m of a selected road
                         centreline, for each d in centre_bands_m
                         (centre_m: distance raster from centre_distance()).
        share_kept, share_detached, share_road_within
                         shares of its cells with fate 1, 4 and 5.
    """
    footprint = road > 0
    touching = np.unique(after[ndimage.binary_dilation(footprint, structure=np.ones((3, 3), bool))])
    touching = touching[touching > 0]
    n = int(after.max()) + 1
    is_cand = np.zeros(n, bool)
    is_cand[touching] = True
    cand = np.where(is_cand[after], after, 0)

    cells = np.bincount(cand.ravel(), minlength=n).astype(float)
    # Perimeter in cell sides: sides facing a different id (or the raster edge).
    padded = np.pad(cand, 1)
    perim = np.zeros(n)
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nb = padded[1 + dy:padded.shape[0] - 1 + dy, 1 + dx:padded.shape[1] - 1 + dx]
        perim += np.bincount(cand[nb != cand], minlength=n)
    # Coordinate moments for elongation.
    rows, cols = np.nonzero(cand)
    ids = cand[rows, cols]
    m = lambda v: np.bincount(ids, weights=v, minlength=n) / np.maximum(cells, 1)
    mr, mc = m(rows.astype(float)), m(cols.astype(float))
    vr, vc = m(rows.astype(float) ** 2) - mr ** 2, m(cols.astype(float) ** 2) - mc ** 2
    cv = m(rows.astype(float) * cols) - mr * mc
    half_tr, det_term = (vr + vc) / 2, np.sqrt(((vr - vc) / 2) ** 2 + cv ** 2)
    # +1/12: variance of a uniform cell, so a one-cell-wide ribbon has a
    # finite ratio.
    elong = np.sqrt((half_tr + det_term + 1 / 12) / (half_tr - det_term + 1 / 12))
    near = ndimage.distance_transform_edt(~footprint) * grid.cell_size <= near_m
    near_share = np.bincount(cand[near], minlength=n) / np.maximum(cells, 1)
    centre_share = {f"share_within_{d:g}m": np.bincount(cand[centre_m <= d], minlength=n) / np.maximum(cells, 1)
                    for d in centre_bands_m}
    share = {name: np.bincount(cand[fate == code], minlength=n) / np.maximum(cells, 1)
             for name, code in (("share_kept", 1), ("share_detached", 4), ("share_road_within", 5))}

    polys = [(int(v), shape(geom)) for geom, v in
             features.shapes(cand.astype(np.int32), mask=cand > 0, connectivity=8, transform=grid.transform)]
    frame = gpd.GeoDataFrame(pd.DataFrame(polys, columns=["patch", "geometry"]), crs=grid.crs)
    frame = frame.dissolve(by="patch").reset_index()
    i = frame["patch"].to_numpy()
    return frame.assign(area_ha=cells[i] * grid.cell_size ** 2 / 10_000,
                        shape_index=perim[i] / (4 * np.sqrt(cells[i])),
                        elongation=elong[i], share_near_road=near_share[i],
                        **{k: v[i] for k, v in centre_share.items()},
                        **{k: v[i] for k, v in share.items()})


def centre_distance(roads, grid) -> np.ndarray:
    """Distance in metres from each cell centre to the nearest cell crossed
    by a selected road centreline (cells within half a cell of a line count
    as 0, so this is accurate to about 12.5 m)."""
    line = features.rasterize(((g, 1) for g in roads.geometry), out_shape=(grid.height, grid.width),
                              transform=grid.transform, fill=0, dtype=np.uint8, all_touched=True)
    return ndimage.distance_transform_edt(line == 0) * grid.cell_size


def one_layer(path: Path):
    bands, grid = read_bands(path)
    return next(iter(bands.values())), grid


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", default=None)
    parser.add_argument("--footprint-half-width-m", type=float, default=12.5)
    parser.add_argument("--closing-radius-m", type=float, nargs="+", default=[50.0, 100.0])
    parser.add_argument("--fate-min-ha", type=float, nargs="+", default=[0.4, 5.0])
    parser.add_argument("--shape-rule", nargs="*", default=["closing_50m"])
    args = parser.parse_args(argv)

    cfg = load_run_config(run=args.run)
    layers = Path(cfg["derived_dir"]) / cfg["run_name"] / "neighbourhood" / "layers"
    out_dir = Path(cfg["derived_dir"]) / cfg["run_name"] / "roads_diagnostic" / f"hw{args.footprint_half_width_m:g}m"
    out_dir.mkdir(parents=True, exist_ok=True)

    built_mask, grid = one_layer(layers / "masks_base" / "built.tif")
    built = built_mask == 1
    cell = grid.cell_size
    cell_area_ha = cell ** 2 / 10_000

    left, top = grid.transform.c, grid.transform.f
    bounds = (left, top - grid.height * cell, left + grid.width * cell, top)
    roads = read_roads(bounds)
    road, cats = rasterise_footprint(roads, grid, args.footprint_half_width_m)
    centre_m = centre_distance(roads, grid) if args.shape_rule else None
    road_built = built & (road > 0)
    nonroad_built = built & (road == 0)
    print(f"{len(roads):,} selected road links; {road_built.sum():,} built road cells "
          f"of {(road > 0).sum():,} footprint cells")

    reach = max(1, int(round(args.footprint_half_width_m / cell)))
    rules = {"adjacent": within_adjacent(nonroad_built, road_built, reach)}
    for r in args.closing_radius_m:
        rules[f"closing_{r:g}m"] = within_closing(nonroad_built, road_built, r / cell)
        closed = rules[f"closing_{r:g}m"]
        for variant, road_only in (("road", True), ("all", False)):
            extra = fill_road_holes(nonroad_built | closed, road_built & ~closed, road_only)
            rules[f"closing_{r:g}m_holes_{variant}"] = closed | extra
    rules["bua"] = within_bua(road_built, grid, bounds)

    by_cat, rows = [], []
    for name, within in rules.items():
        between = road_built & ~within
        counts = lambda m: np.bincount(road[m], minlength=len(cats) + 1)[cats["code"]]
        by_cat.append(cats.assign(rule=name, built_road_cells=counts(road_built),
                                  within=counts(within), between=counts(between)))
        new_built = nonroad_built | within
        for min_ha in cfg["neighbourhood"]["min_settlement_ha"]:
            summary, fate = compare_settlements(built, new_built, between, within, min_ha, cell_area_ha)
            rows.append({"rule": name, **summary})
            if min_ha in args.fate_min_ha:
                write_bands(out_dir / f"fate_{name}_{min_ha:g}ha.tif", {"fate": fate}, grid, "uint8", 0)
                if name in args.shape_rule:
                    after, _ = settlements(new_built, min_ha, cell_area_ha)
                    shapes_ = patch_shapes(after, road, fate, centre_m, grid)
                    path = out_dir / f"patches_{name}_{min_ha:g}ha.fgb"  # FlatGeobuf: GeoPackage (SQLite) locks fail when Windows QGIS reads over \\wsl$
                    path.unlink(missing_ok=True)
                    shapes_.to_file(path, driver="FlatGeobuf")
                    print(f"{name} {min_ha:g} ha: {len(shapes_):,} settlements touch the footprint")


    tables = {"roads_by_category": pd.concat(by_cat), "settlements": pd.DataFrame(rows)}
    tables["roads_by_category"]["share_between"] = (
        tables["roads_by_category"]["between"] / tables["roads_by_category"]["built_road_cells"])
    for name, table in tables.items():
        table.to_csv(out_dir / f"{name}.csv", index=False)
        with pd.option_context("display.width", 250, "display.max_columns", 20):
            print(f"\n{name}\n", table.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
