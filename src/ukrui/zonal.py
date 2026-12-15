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
from exactextract.raster import RasterioRasterSource

from ukrui.io import check_metric_crs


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
