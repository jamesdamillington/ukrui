"""Zonal summaries of LCM rasters: land cover composition within each zone.
Port of R/zonal.R.

exactextract (the C++ engine behind R's exactextractr) weights each pixel by
the fraction of it covered by the zone, which matters for small urban LSOAs
at 25 m resolution.
"""

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from exactextract import exact_extract
from exactextract.raster import NumPyRasterSource, RasterioRasterSource

from ukrui import MASK_NODATA
from ukrui.classic import classic_levels
from ukrui.io import Grid, check_metric_crs, check_same_grid, read_bands


def class_fraction_name(class_code: int) -> str:
    """Column name for the fraction of an LCM class in a zone, e.g. "lcm_c01"."""
    return f"lcm_c{int(class_code):02d}"


def _band_index(src, name: str) -> int:
    """1-based index of the band with this description."""
    descriptions = list(src.descriptions)
    if name not in descriptions:
        raise KeyError(f"No band named {name}; bands are {descriptions}")
    return descriptions.index(name) + 1


def _check_same_crs(src, zones: gpd.GeoDataFrame) -> None:
    # Areas are reported in m2, so the raster must be in metres. Reprojecting
    # is left to the caller: whether to transform zones or raster is a
    # decision.
    check_metric_crs(src.crs, f"Raster {src.name}")
    if zones.crs != src.crs:
        raise ValueError("Raster and zones have different CRS.")


def _check_same_crs_grid(grid: Grid, zones: gpd.GeoDataFrame) -> None:
    """As _check_same_crs, for a grid already read (Grid checks metres)."""
    if zones.crs != grid.crs:
        raise ValueError("Raster and zones have different CRS.")


def zonal_class_fractions(
    lcm_path: str | Path, zones: gpd.GeoDataFrame, id_field: str, class_codes: list[int], band: str = "class"
) -> pd.DataFrame:
    """Fraction of each LCM class within each zone.

    Fractions are of the valid (non-NoData) area of each zone, so they sum to
    1 wherever a zone has any valid pixels, and are NaN where it has none.

    Returns a DataFrame: id_field, one lcm_cNN column per class in
    class_codes (0 where a class is absent), valid_area_m2, zone_area_m2,
    valid_area_share.
    """
    with rasterio.open(lcm_path) as src:
        _check_same_crs(src, zones)
        cell_area_m2 = abs(src.res[0] * src.res[1])
        # "count" is the coverage-weighted number of valid cells in each zone;
        # "unique" and "frac" are aligned lists: each class found in the zone
        # and its coverage-weighted share of the valid cells.
        extracted = exact_extract(
            RasterioRasterSource(src, _band_index(src, band)), zones,
            ["count", "unique", "frac"], include_cols=[id_field], output="pandas",
        )

    long = extracted[[id_field, "unique", "frac"]].explode(["unique", "frac"]).dropna(subset=["unique"])
    observed = set(long["unique"].astype(int))
    unexpected = sorted(observed - set(class_codes))
    if unexpected:
        raise ValueError(f"Raster contains class codes not in the scheme: {unexpected}")

    fractions = (
        long.assign(column=long["unique"].astype(int).map(class_fraction_name), frac=long["frac"].astype(float))
        .pivot(index=id_field, columns="column", values="frac")
        # Classes absent from every zone still get a column, so output
        # columns are the same for every run.
        .reindex(index=extracted[id_field], columns=[class_fraction_name(c) for c in class_codes])
        .fillna(0.0)
        .reset_index()
    )
    has_data = (extracted["count"] > 0).to_numpy()
    class_columns = [class_fraction_name(c) for c in class_codes]
    # Fractions are undefined for zones with no valid pixels.
    fractions.loc[~has_data, class_columns] = np.nan

    valid_area_m2 = extracted["count"].to_numpy() * cell_area_m2
    zone_area_m2 = zones.geometry.area.to_numpy()
    return fractions.assign(
        valid_area_m2=valid_area_m2,
        zone_area_m2=zone_area_m2,
        valid_area_share=valid_area_m2 / zone_area_m2,
    )


def zonal_confidence_summary(lcm_path: str | Path, zones: gpd.GeoDataFrame, id_field: str) -> pd.DataFrame:
    """Coverage-weighted mean LCM classification confidence within each zone
    (probability and purity bands, 0-100), as an indicator of how reliable
    each zone's composition is.

    Returns a DataFrame: id_field, mean_probability, mean_purity.
    """
    with rasterio.open(lcm_path) as src:
        _check_same_crs(src, zones)
        means = {
            f"mean_{band}": exact_extract(
                RasterioRasterSource(src, _band_index(src, band)), zones, ["mean"], output="pandas"
            )["mean"].to_numpy()
            for band in ["probability", "purity"]
        }
    return pd.DataFrame({id_field: zones[id_field].to_numpy(), **means})


def summarise_class_groups(
    class_fractions: pd.DataFrame, groups: dict[str, list[int]], id_field: str, prefix: str = "grp_"
) -> pd.DataFrame:
    """Sum class fractions into groups (e.g. class_groups or expanded
    composite_groups from the config). NaN fractions stay NaN in the sums.

    Returns a DataFrame: id_field and one <prefix><group> column per group.
    Raises KeyError for a class code with no fraction column.
    """
    sums = {
        f"{prefix}{group}": class_fractions[[class_fraction_name(c) for c in codes]].sum(axis=1, skipna=False)
        for group, codes in groups.items()
    }
    return pd.concat([class_fractions[[id_field]], pd.DataFrame(sums)], axis=1)


def zone_composition(
    lcm_path: str | Path,
    zones: gpd.GeoDataFrame,
    id_field: str,
    class_codes: list[int],
    class_groups: dict[str, list[int]],
    composite_groups: dict[str, list[int]],
) -> pd.DataFrame:
    """The zone composition table, with R's columns: class fractions, area
    columns, group sums (grp_), composite sums (cmp_), then confidence."""
    fractions = zonal_class_fractions(lcm_path, zones, id_field, class_codes)
    return (
        fractions
        .merge(summarise_class_groups(fractions, class_groups, id_field, "grp_"), on=id_field)
        .merge(summarise_class_groups(fractions, composite_groups, id_field, "cmp_"), on=id_field)
        .merge(zonal_confidence_summary(lcm_path, zones, id_field), on=id_field)
    )


def zonal_patch_areas(ids_path: str | Path, zones: gpd.GeoDataFrame, id_field: str) -> pd.DataFrame:
    """Area of each vegetation patch within each zone, in hectares, weighted
    by the fraction of each cell the zone covers.

    Long table, one row per zone and patch it overlaps, so that R can sum
    the area of patches meeting any patch rule (e.g. interface islands from
    vegetation_patch_sides.csv) per zone without a raster per rule.

    Args:
        ids_path: single-band patch id raster (patch_ids_vegetation layer),
            0 = not a patch (its NoData value, so left out).
        zones: zone polygons in the raster's CRS.
        id_field: zone id column.

    Returns:
        DataFrame: id_field, patch_id (int), area_ha. Zones overlapping no
        patch have no rows.
    """
    with rasterio.open(ids_path) as src:
        _check_same_crs(src, zones)
        if src.count != 1:
            raise ValueError(f"{ids_path} has {src.count} bands; expected one patch id layer.")
        cell_area_ha = abs(src.res[0] * src.res[1]) / 10_000
        # "count" is the coverage-weighted number of patch cells in the zone;
        # "unique" and "frac" are aligned lists of the patch ids found and
        # their coverage-weighted shares of those cells.
        extracted = exact_extract(
            RasterioRasterSource(src, 1), zones, ["count", "unique", "frac"], include_cols=[id_field],
            output="pandas",
        )
    long = extracted.explode(["unique", "frac"]).dropna(subset=["unique"])
    return pd.DataFrame({
        id_field: long[id_field].to_numpy(),
        "patch_id": long["unique"].astype(np.int64).to_numpy(),
        "area_ha": (long["frac"].astype(float) * long["count"].astype(float) * cell_area_ha).to_numpy(),
    })


def _numpy_source(values: np.ndarray, grid: Grid, name: str, nodata=None) -> NumPyRasterSource:
    """An in-memory raster on grid, so masked layers need no temporary files.
    name prefixes its output columns when several rasters go in one call."""
    t = grid.transform
    return NumPyRasterSource(
        values, xmin=t.c, ymin=t.f + grid.height * t.e, xmax=t.c + grid.width * t.a, ymax=t.f,
        nodata=nodata, name=name, srs_wkt=grid.crs.to_wkt(),
    )


def _column(raster: str, op: str, n_rasters: int) -> str:
    """exactextract's output column: prefixed with the raster name only when
    several rasters go in one call."""
    return f"{raster}_{op}" if n_rasters > 1 else op


def _read_single(path: str | Path) -> tuple[np.ndarray, Grid]:
    """The one band of a single-band layer, with its grid."""
    bands, grid = read_bands(path)
    if len(bands) != 1:
        raise ValueError(f"{path} has {len(bands)} bands; expected one layer.")
    return next(iter(bands.values())), grid


def zonal_edge_by_patch(
    sides_path: str | Path, patch_id_path: str | Path, settlement_area_path: str | Path,
    zones: gpd.GeoDataFrame, id_field: str, min_settlement_ha: list[float],
) -> pd.DataFrame:
    """Urban edge length in each zone, per vegetation patch it faces, counting
    only settlement cells in settlement patches of at least each S.

    Edge is cell sides facing vegetation times the cell size, assigned to the
    zone holding the settlement cell and weighted by the fraction of the cell
    the zone covers (wiki RUI definition, "Edge length"). Each cell's sides
    all count against the largest vegetation patch it touches (edge_patch_id;
    see ukrui.edges), so R can class each piece of edge by its patch: island
    edge if the patch is an island, classic edge if it is at least L and not
    an island, for any definition (decided 2026-12-21).

    Args:
        sides_path: edge_sides layer (0-4 sides; 255 NoData).
        patch_id_path: edge_patch_id layer for the same composite and
            settlement size (0 = no vegetation side).
        settlement_area_path: settlement_patch_area layer (ha of the
            settlement patch each cell is in; NaN off settlement).
        zones: zone polygons in the rasters' CRS.
        id_field: zone id column.
        min_settlement_ha: classic minimum settlement sizes S. The edge
            layer's own minimum must not exceed them (not checked here).

    Returns:
        Long DataFrame: id_field, min_settlement_ha, patch_id, edge_m. A zone
        has no row for a patch its qualifying edge does not face.
    """
    sides, sides_grid = _read_single(sides_path)
    patch_ids, ids_grid = _read_single(patch_id_path)
    area, area_grid = _read_single(settlement_area_path)
    grid = check_same_grid(sides_grid, ids_grid, area_grid)
    _check_same_crs_grid(grid, zones)
    has_edge = (sides > 0) & (sides != MASK_NODATA) & (patch_ids > 0)
    tables = []
    for min_ha in min_settlement_ha:
        # NaN area (off settlement) compares False, so only settlement cells pass.
        keep = has_edge & (area >= min_ha)
        kept_sides = np.where(keep, sides, 0).astype(np.float64)
        kept_ids = np.where(keep, patch_ids, 0).astype(np.int32)
        # One pass (the cost is in the zone-cell overlaps, not the rasters):
        # the sum of coverage-weighted sides per zone ("sides_sum"), and each
        # patch's share of those sides ("ids_weights_weighted_frac": the id
        # raster's unique values, weighted by sides). Other columns unused.
        sides_source = _numpy_source(kept_sides, grid, "sides")
        extracted = exact_extract(
            [_numpy_source(kept_ids, grid, "ids", nodata=0), sides_source], zones,
            ["unique", "weighted_frac", "sum"], weights=_numpy_source(kept_sides, grid, "weights"),
            include_cols=[id_field], output="pandas",
        )
        unique, frac = "ids_unique", "ids_weights_weighted_frac"
        long = extracted.explode([unique, frac]).dropna(subset=[unique])
        tables.append(pd.DataFrame({
            id_field: long[id_field].to_numpy(),
            "min_settlement_ha": min_ha,
            "patch_id": long[unique].astype(np.int64).to_numpy(),
            "edge_m": (long[frac].astype(float) * long["sides_sum"].astype(float) * grid.cell_size).to_numpy(),
        }))
    return pd.concat(tables, ignore_index=True)


def zonal_settlement_area(
    settlement_area_path: str | Path, zones: gpd.GeoDataFrame, id_field: str, min_settlement_ha: list[float],
) -> pd.DataFrame:
    """Area of settlement in settlement patches of at least each S, per zone:
    the denominator for edge length per settlement area.

    Args:
        settlement_area_path: settlement_patch_area layer (NaN off settlement).
        zones: zone polygons in the raster's CRS.
        id_field: zone id column.
        min_settlement_ha: minimum settlement sizes S.

    Returns:
        Long DataFrame: id_field, min_settlement_ha, settlement_ha; one row
        per zone and S, zero included.
    """
    area, grid = _read_single(settlement_area_path)
    _check_same_crs_grid(grid, zones)
    # All S in one pass, one 0/1 raster each (NaN area compares False).
    sources = [_numpy_source((area >= min_ha).astype(np.float32), grid, f"s{i}")
               for i, min_ha in enumerate(min_settlement_ha)]
    totals = exact_extract(sources, zones, ["sum"], include_cols=[id_field], output="pandas")
    return pd.concat([
        pd.DataFrame({
            id_field: totals[id_field].to_numpy(),
            "min_settlement_ha": min_ha,
            "settlement_ha": totals[_column(f"s{i}", "sum", len(sources))].astype(float).to_numpy() * grid.cell_area_ha,
        })
        for i, min_ha in enumerate(min_settlement_ha)
    ], ignore_index=True)


def zonal_classic_levels(
    settlement_area_path: str | Path, distance_paths: list[str | Path], large_patch_ha: list[float],
    zones: gpd.GeoDataFrame, id_field: str, reach_m: list[float], min_settlement_ha: list[float],
) -> pd.DataFrame:
    """Settlement area per zone by classic level: the largest vegetation patch
    size L within surface reach d, for settlement patches of at least S.

    The "levels design" (decided 2026-12-21): cells are coded by the largest
    swept L they reach (ukrui.classic.classic_levels), so R gets the classic
    test for every L from one table: classic settlement under L is the sum
    of rows with large_patch_ha >= L. Type order (island, isolated, intermix
    before classic) is not applied here; classic is a candidate test.

    Args:
        settlement_area_path: settlement_patch_area layer (NaN off settlement).
        distance_paths: surface distance layers in metres, one per value of
            large_patch_ha and in the same order: surface_distance_vegetation
            for L = 0 (any patch), then surface_distance_large_patch layers.
        large_patch_ha: increasing L values in ha, e.g. [0, 50, 100, 500].
        zones: zone polygons in the rasters' CRS.
        id_field: zone id column.
        reach_m: surface reach values d in metres.
        min_settlement_ha: classic minimum settlement sizes S.

    Returns:
        Long DataFrame: id_field, min_settlement_ha, reach_m, large_patch_ha,
        settlement_ha. Only levels reached get rows: settlement reaching no
        vegetation within d is the zone's settlement area (from
        zonal_settlement_area) less these rows.
    """
    if len(distance_paths) != len(large_patch_ha):
        raise ValueError("one distance layer is needed per value in large_patch_ha.")
    area, grid = _read_single(settlement_area_path)
    distances = []
    for path in distance_paths:
        values, distance_grid = _read_single(path)
        check_same_grid(grid, distance_grid)
        distances.append(values)
    _check_same_crs_grid(grid, zones)
    tables = []
    for min_ha in min_settlement_ha:
        settlement = (area >= min_ha).astype(np.uint8)
        # One raster per d, all in one pass; level 0 (no vegetation within
        # d, or not settlement >= S) is NoData so it gets no rows.
        names = [f"d{i}" for i in range(len(reach_m))]
        sources = [_numpy_source(classic_levels(settlement, distances, large_patch_ha, reach), grid, name, nodata=0)
                   for name, reach in zip(names, reach_m)]
        n = len(sources)
        extracted = exact_extract(sources, zones, ["count", "unique", "frac"], include_cols=[id_field],
                                  output="pandas")
        for name, reach in zip(names, reach_m):
            unique, frac, count = (_column(name, op, n) for op in ("unique", "frac", "count"))
            long = extracted[[id_field, unique, frac, count]].explode([unique, frac]).dropna(subset=[unique])
            levels = long[unique].astype(int).to_numpy()  # k means L = large_patch_ha[k - 1]
            tables.append(pd.DataFrame({
                id_field: long[id_field].to_numpy(),
                "min_settlement_ha": min_ha,
                "reach_m": reach,
                "large_patch_ha": np.asarray(large_patch_ha, dtype=float)[levels - 1],
                "settlement_ha": (long[frac].astype(float) * long[count].astype(float) * grid.cell_area_ha).to_numpy(),
            }))
    return pd.concat(tables, ignore_index=True)
