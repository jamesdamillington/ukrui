"""Tests for src/ukrui/zonal.py, mirroring tests/testthat/test-zonal.R with
the same synthetic raster and zones."""

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from affine import Affine
from rasterio.crs import CRS
from shapely.geometry import box

from ukrui.io import Grid, write_bands
from ukrui.zonal import (
    class_fraction_name,
    summarise_class_groups,
    zonal_class_fractions,
    zonal_classic_levels,
    zonal_confidence_summary,
    zonal_edge_by_patch,
    zonal_patch_areas,
    zonal_settlement_area,
    zone_composition,
)

CODES = list(range(1, 22))

# The R helper make_test_class_raster(): 4x4, 25 m, 0 = NoData.
CLASSES = np.array([
    [1, 1, 20, 20],
    [1, 1, 20, 20],
    [4, 4, 21, 0],
    [4, 4, 21, 0],
], dtype=np.uint8)
GRID = Grid(4, 4, Affine(25, 0, 0, 0, -25, 100), CRS.from_epsg(27700))


def zones(crs=27700):
    """The R helper make_test_zones()."""
    return gpd.GeoDataFrame(
        {"zone_id": ["left", "right", "na_only"]},
        geometry=[box(0, 0, 50, 100), box(50, 0, 100, 100), box(75, 0, 100, 50)],
        crs=crs,
    )


@pytest.fixture
def lcm(tmp_path):
    probability = np.tile(np.array([80, 40], dtype=np.uint8), (4, 2))  # alternates by column
    purity = np.full((4, 4), 100, dtype=np.uint8)
    return write_bands(tmp_path / "lcm.tif", {"class": CLASSES, "probability": probability, "purity": purity},
                       GRID, "uint8", 0)


def by_zone(table):
    return table.set_index("zone_id")


def test_class_fractions_match_the_known_raster_layout(lcm):
    f = by_zone(zonal_class_fractions(lcm, zones(), "zone_id", CODES))

    assert f.loc["left", "lcm_c01"] == pytest.approx(0.5, abs=1e-6)
    assert f.loc["left", "lcm_c04"] == pytest.approx(0.5, abs=1e-6)
    assert f.loc["right", "lcm_c20"] == pytest.approx(4 / 6, abs=1e-6)
    assert f.loc["right", "lcm_c21"] == pytest.approx(2 / 6, abs=1e-6)


def test_output_has_one_column_per_class_absent_classes_are_zero(lcm):
    f = by_zone(zonal_class_fractions(lcm, zones(), "zone_id", CODES))

    assert all(class_fraction_name(c) in f.columns for c in CODES)
    # Class 2 occurs in no zone; class 20 occurs, but not in the left zone.
    assert f.loc["left", "lcm_c02"] == 0
    assert f.loc["left", "lcm_c20"] == 0


def test_fractions_sum_to_1_and_nodata_pixels_are_excluded(lcm):
    f = by_zone(zonal_class_fractions(lcm, zones(), "zone_id", CODES))
    class_columns = [class_fraction_name(c) for c in CODES]

    np.testing.assert_allclose(f.loc[["left", "right"], class_columns].sum(axis=1), [1, 1], atol=1e-6)
    # Right zone: 6 valid cells of 625 m2 out of 8.
    assert f.loc["right", "valid_area_m2"] == 6 * 625
    assert f.loc["right", "valid_area_share"] == 0.75


def test_zones_with_no_valid_pixels_get_nan_fractions(lcm):
    f = by_zone(zonal_class_fractions(lcm, zones(), "zone_id", CODES))

    assert np.isnan(f.loc["na_only", "lcm_c01"])
    assert f.loc["na_only", "valid_area_m2"] == 0


def test_invalid_inputs_raise_errors(lcm):
    with pytest.raises(ValueError, match="not in the scheme"):
        zonal_class_fractions(lcm, zones(), "zone_id", list(range(1, 6)))
    with pytest.raises(ValueError, match="different CRS"):
        zonal_class_fractions(lcm, zones().to_crs(4326), "zone_id", CODES)


def test_raster_in_degrees_is_refused(tmp_path):
    # Written directly: Grid itself refuses a CRS in degrees.
    path = tmp_path / "lcm_degrees.tif"
    profile = dict(driver="GTiff", width=4, height=4, count=1, dtype="uint8", nodata=0,
                   crs="EPSG:4326", transform=Affine(0.001, 0, 0, 0, -0.001, 0.004))
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(CLASSES, 1)
        dst.set_band_description(1, "class")

    with pytest.raises(ValueError, match="metres"):
        zonal_class_fractions(path, zones(4326), "zone_id", CODES)


def test_confidence_summary_gives_coverage_weighted_means(lcm):
    confidence = zonal_confidence_summary(lcm, zones(), "zone_id")

    assert list(confidence.columns) == ["zone_id", "mean_probability", "mean_purity"]
    left = by_zone(confidence).loc["left"]
    assert left["mean_probability"] == pytest.approx(60)  # half 80, half 40
    assert left["mean_purity"] == pytest.approx(100)


def test_group_sums_add_the_right_class_fractions(lcm):
    f = zonal_class_fractions(lcm, zones(), "zone_id", CODES)

    grouped = by_zone(summarise_class_groups(f, {"built": [20, 21], "green": [1, 4]}, "zone_id"))

    assert list(grouped.columns) == ["grp_built", "grp_green"]
    assert grouped.loc["left", "grp_green"] == pytest.approx(1, abs=1e-6)
    assert grouped.loc["right", "grp_built"] == pytest.approx(1, abs=1e-6)
    assert np.isnan(grouped.loc["na_only", "grp_built"])
    # Unknown class codes in a group fail rather than silently drop.
    with pytest.raises(KeyError):
        summarise_class_groups(f, {"bad": [99]}, "zone_id")


def test_zone_composition_has_the_columns_of_the_r_table(lcm):
    table = zone_composition(lcm, zones(), "zone_id", CODES, {"built": [20, 21]}, {"veg": [1, 4]})

    assert list(table.columns) == (
        ["zone_id"] + [class_fraction_name(c) for c in CODES]
        + ["valid_area_m2", "zone_area_m2", "valid_area_share", "grp_built", "cmp_veg",
           "mean_probability", "mean_purity"]
    )
    assert len(table) == 3


def test_zonal_patch_areas_weights_cells_by_zone_coverage(tmp_path):
    # Patches 1 (left column pair, top) and 7 (bottom row); 0 = not a patch.
    ids = np.array([
        [1, 1, 0, 0],
        [1, 1, 0, 0],
        [0, 0, 0, 0],
        [7, 7, 7, 7],
    ], dtype=np.uint32)
    path = write_bands(tmp_path / "ids.tif", {"veg": ids}, GRID, "uint32", 0)
    zones_ = gpd.GeoDataFrame(
        {"zone_id": ["left", "half_cell", "empty"]},
        # left: columns 0-1; half_cell: half of cell (3, 3); empty: no patch.
        geometry=[box(0, 0, 50, 100), box(87.5, 0, 100, 25), box(50, 50, 100, 100)],
        crs=27700,
    )

    table = zonal_patch_areas(path, zones_, "zone_id")
    area = {(z, p): a for z, p, a in table.itertuples(index=False)}

    cell_ha = 0.0625
    assert area[("left", 1)] == pytest.approx(4 * cell_ha)
    assert area[("left", 7)] == pytest.approx(2 * cell_ha)
    assert area[("half_cell", 7)] == pytest.approx(0.5 * cell_ha)
    assert "empty" not in set(table["zone_id"])
    assert table["patch_id"].dtype == np.int64


# Edge tables (classic interface, 2026-12-21). Settlement cells in column 0
# (a 30 ha settlement patch) and column 3, rows 2-3 (a 60 ha one); sides =
# cell sides facing vegetation; patch id = the vegetation patch they face.
EDGE_SIDES = np.array([
    [1, 0, 0, 0],
    [2, 0, 0, 0],
    [0, 0, 0, 3],
    [0, 0, 0, 1],
], dtype=np.uint8)
EDGE_IDS = np.array([
    [5, 0, 0, 0],
    [6, 0, 0, 0],
    [0, 0, 0, 5],
    [0, 0, 0, 5],
], dtype=np.int32)
SETTLEMENT_HA = np.array([
    [30, np.nan, np.nan, np.nan],
    [30, np.nan, np.nan, np.nan],
    [30, np.nan, np.nan, 60],
    [30, np.nan, np.nan, 60],
], dtype=np.float32)
EDGE_ZONES = gpd.GeoDataFrame(
    {"zone_id": ["left", "right", "half_cell"]},
    # left: columns 0-1; right: columns 2-3; half_cell: half of cell (3, 3).
    geometry=[box(0, 0, 50, 100), box(50, 0, 100, 100), box(87.5, 0, 100, 25)],
    crs=27700,
)


@pytest.fixture
def edge_layers(tmp_path):
    return {
        "sides_path": write_bands(tmp_path / "sides.tif", {"s": EDGE_SIDES}, GRID, "uint8", 255),
        "patch_id_path": write_bands(tmp_path / "ids.tif", {"s": EDGE_IDS}, GRID, "int32", 0),
        "settlement_area_path": write_bands(tmp_path / "area.tif", {"a": SETTLEMENT_HA}, GRID, "float32", None),
    }


def edge_lookup(table):
    return {(r.zone_id, r.min_settlement_ha, r.patch_id): r.edge_m for r in table.itertuples()}


def test_edge_by_patch_sums_sides_times_cell_size_per_facing_patch(edge_layers):
    edge = edge_lookup(zonal_edge_by_patch(**edge_layers, zones=EDGE_ZONES, id_field="zone_id",
                                           min_settlement_ha=[20]))

    assert edge[("left", 20, 5)] == pytest.approx(25)  # cell (0, 0): 1 side x 25 m
    assert edge[("left", 20, 6)] == pytest.approx(50)  # cell (1, 0): 2 sides x 25 m
    assert edge[("right", 20, 5)] == pytest.approx(100)  # 3 + 1 sides
    # Cell (3, 3) is half in the zone: its one side counts half.
    assert edge[("half_cell", 20, 5)] == pytest.approx(12.5)
    assert len(edge) == 4  # no rows for patches a zone's edge does not face


def test_edge_by_patch_keeps_only_settlement_patches_of_at_least_s(edge_layers):
    table = zonal_edge_by_patch(**edge_layers, zones=EDGE_ZONES, id_field="zone_id", min_settlement_ha=[20, 50])
    edge = edge_lookup(table)

    assert not any(key[0] == "left" and key[1] == 50 for key in edge)  # 30 ha settlement < 50
    assert edge[("right", 50, 5)] == pytest.approx(100)  # 60 ha settlement >= 50: its 4 sides x 25 m
    assert set(table.columns) == {"zone_id", "min_settlement_ha", "patch_id", "edge_m"}


def test_settlement_area_counts_settlement_cells_in_patches_of_at_least_s(edge_layers):
    table = zonal_settlement_area(edge_layers["settlement_area_path"], EDGE_ZONES, "zone_id",
                                  min_settlement_ha=[20, 50])
    area = {(r.zone_id, r.min_settlement_ha): r.settlement_ha for r in table.itertuples()}

    assert area[("left", 20)] == pytest.approx(4 * 0.0625)  # column 0: four cells of the 30 ha settlement
    assert area[("left", 50)] == 0  # every zone and S has a row, zero included
    assert area[("right", 50)] == pytest.approx(2 * 0.0625)  # cells (2, 3) and (3, 3), 60 ha settlement
    assert area[("half_cell", 20)] == pytest.approx(0.5 * 0.0625)  # half of cell (3, 3)


def test_settlement_area_works_with_a_single_s(edge_layers):
    table = zonal_settlement_area(edge_layers["settlement_area_path"], EDGE_ZONES, "zone_id", min_settlement_ha=[50])

    # Cells (2, 3) and (3, 3); the 30 ha settlement on the left is under 50 ha.
    assert table.set_index("zone_id").loc["right", "settlement_ha"] == pytest.approx(2 * 0.0625)


def test_edge_by_patch_refuses_layers_on_different_grids(edge_layers, tmp_path):
    shifted = Grid(4, 4, Affine(25, 0, 25, 0, -25, 100), CRS.from_epsg(27700))
    edge_layers["patch_id_path"] = write_bands(tmp_path / "shifted.tif", {"s": EDGE_IDS}, shifted, "int32", 0)

    with pytest.raises(ValueError):
        zonal_edge_by_patch(**edge_layers, zones=EDGE_ZONES, id_field="zone_id", min_settlement_ha=[20])


# Classic levels (2026-12-21), on the same settlement cells as the edge
# tests. Surface distance (m) to any vegetation patch and to patches of at
# least 50 ha; off settlement the values do not matter.
INF = np.inf
DIST_ANY = np.array([
    [10, INF, INF, INF],
    [10, INF, INF, INF],
    [80, INF, INF, 30],
    [200, INF, INF, 30],
], dtype=np.float32)
DIST_50 = np.array([
    [10, INF, INF, INF],
    [120, INF, INF, INF],
    [120, INF, INF, 90],
    [INF, INF, INF, 30],
], dtype=np.float32)


@pytest.fixture
def classic_layers(tmp_path, edge_layers):
    return {
        "settlement_area_path": edge_layers["settlement_area_path"],
        "distance_paths": [write_bands(tmp_path / "d_any.tif", {"d": DIST_ANY}, GRID, "float32", None),
                           write_bands(tmp_path / "d_50.tif", {"d": DIST_50}, GRID, "float32", None)],
        "large_patch_ha": [0, 50],
    }


def classic_lookup(table):
    return {(r.zone_id, r.min_settlement_ha, r.reach_m, r.large_patch_ha): r.settlement_ha
            for r in table.itertuples()}


def test_classic_levels_give_settlement_area_by_largest_patch_size_within_reach(classic_layers):
    area = classic_lookup(zonal_classic_levels(**classic_layers, zones=EDGE_ZONES, id_field="zone_id",
                                               reach_m=[25, 100], min_settlement_ha=[20]))
    cell = 0.0625

    # d = 25: cell (0, 0) reaches a 50 ha patch (10 m), (1, 0) only a smaller
    # one (10 m to any patch, 120 m to a 50 ha one).
    assert area[("left", 20, 25, 50)] == pytest.approx(cell)  # (0, 0)
    assert area[("left", 20, 25, 0)] == pytest.approx(cell)  # (1, 0)
    assert not any(k[0] == "right" and k[2] == 25 for k in area)  # 30 m is beyond 25 m
    # d = 100: (2, 0) now reaches a small patch; (3, 0) at 200 m reaches none.
    assert area[("left", 20, 100, 0)] == pytest.approx(2 * cell)  # (1, 0) and (2, 0): 120 m to 50 ha
    # (2, 3) at 90 m and (3, 3) at 30 m from a 50 ha patch.
    assert area[("right", 20, 100, 50)] == pytest.approx(2 * cell)
    assert area[("half_cell", 20, 100, 50)] == pytest.approx(0.5 * cell)  # half of (3, 3)


def test_classic_levels_keep_only_settlement_patches_of_at_least_s(classic_layers):
    table = zonal_classic_levels(**classic_layers, zones=EDGE_ZONES, id_field="zone_id",
                                 reach_m=[100], min_settlement_ha=[50])

    assert set(table["zone_id"]) == {"right", "half_cell"}  # the 30 ha settlement drops out
    assert set(table.columns) == {"zone_id", "min_settlement_ha", "reach_m", "large_patch_ha", "settlement_ha"}


def test_classic_levels_need_one_distance_layer_per_patch_size(classic_layers):
    classic_layers["large_patch_ha"] = [0, 50, 100]
    with pytest.raises(ValueError):
        zonal_classic_levels(**classic_layers, zones=EDGE_ZONES, id_field="zone_id", reach_m=[100],
                             min_settlement_ha=[20])
