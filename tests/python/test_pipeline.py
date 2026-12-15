"""Tests for src/ukrui/pipeline.py: each Snakemake step on small files.
Grids are 4 x 4 cells of 25 m on British National Grid, x and y 0-100."""

import geopandas as gpd
import pytest
import numpy as np
import rasterio
from affine import Affine
from rasterio.crs import CRS
from shapely.geometry import box

from ukrui.io import Grid, read_bands, write_bands
from ukrui.pipeline import clip_step, mask_step, stack_step, study_area_step, zones_step

GRID = Grid(4, 4, Affine(25, 0, 0, 0, -25, 100), CRS.from_epsg(27700))
TAGS = {"PRODUCER": "ukrui python", "RUN": "test"}
CLASSES = np.array([
    [1, 1, 20, 20],
    [1, 1, 20, 20],
    [4, 4, 21, 0],
    [4, 4, 21, 0],
], dtype=np.uint8)


def write_lcm(path):
    probability = np.full((4, 4), 90, np.uint8)
    purity = np.full((4, 4), 80, np.uint8)
    return write_bands(path, {"class": CLASSES, "probability": probability, "purity": purity}, GRID, "uint8", 0)


def frame(*boxes, **columns):
    return gpd.GeoDataFrame(columns, geometry=[box(*b) for b in boxes], crs=27700)


def test_study_area_clip_and_zones_steps_chain_through_files(tmp_path):
    # Source LCM: unnamed bands, as the UKCEH GB file.
    source = tmp_path / "gb.tif"
    with rasterio.open(source, "w", driver="GTiff", width=4, height=4, count=3, dtype="uint8", nodata=0,
                       crs="EPSG:27700", transform=GRID.transform) as dst:
        dst.write(np.stack([CLASSES, CLASSES, CLASSES]))
    boundaries = tmp_path / "area.gpkg"
    frame((0, 50, 50, 100), (50, 50, 100, 100), name=["a", "b"]).to_file(boundaries)  # top half, two parts
    zones = tmp_path / "zones.gpkg"
    frame((0, 50, 50, 100), (0, 0, 50, 50), CODE=["in", "out"]).to_file(zones)
    (tmp_path / "lcm_tiled.qml").write_text("<qgis/>")

    area = study_area_step(boundaries, 10, tmp_path / "study_area_py.gpkg")
    lcm = clip_step(source, area, tmp_path / "lcm_tiled_py.tif", TAGS, style_reference=tmp_path / "lcm_tiled.tif")
    selected = zones_step(zones, "CODE", "LSOA21CD", area, tmp_path / "zones_py.gpkg")

    assert len(gpd.read_file(area, layer="study_area")) == 1  # dissolved
    bands, _ = read_bands(lcm)
    assert list(bands) == ["class", "probability", "purity"]
    # The area is the top half (y 50-100); its 10 m buffer reaches y = 40,
    # so the crop keeps the top three rows, every cell of them touched.
    np.testing.assert_array_equal(bands["class"], CLASSES[:3])
    with rasterio.open(lcm) as src:
        assert src.tags()["RUN"] == "test"
    assert (tmp_path / "lcm_tiled_py.qml").exists()
    assert gpd.read_file(selected)["LSOA21CD"].tolist() == ["in"]


def test_mask_steps_stack_into_a_styled_vrt(tmp_path):
    lcm = write_lcm(tmp_path / "lcm.tif")
    (tmp_path / "masks_base.qml").write_text("<qgis/>")

    built = mask_step(lcm, [20, 21], "built", tmp_path / "layers" / "built_py.tif", TAGS)
    arable = mask_step(lcm, [4], "arable", tmp_path / "layers" / "arable_py.tif", TAGS)
    stack = stack_step({"built": built, "arable": arable}, tmp_path / "masks_base_py.vrt",
                       tmp_path / "masks_base.tif", TAGS)

    bands, _ = read_bands(stack)
    assert list(bands) == ["built", "arable"]
    np.testing.assert_array_equal(bands["built"], [[0, 0, 1, 1], [0, 0, 1, 1], [0, 0, 1, 255], [0, 0, 1, 255]])
    np.testing.assert_array_equal(bands["arable"][2:], [[1, 1, 0, 255], [1, 1, 0, 255]])
    assert (tmp_path / "masks_base_py.qml").exists()


# ---- Neighbourhood steps ---------------------------------------------------------
# Steps only read, call one function and write, so these check the wiring:
# band names, file types and NoData, and that results equal the direct call.

import pandas as pd

from ukrui.distances import straight_distance, surface_distance
from ukrui.patches import patch_area, patch_class_shares, patch_ids, settlement_mask, vegetation_enclosure
from ukrui.pipeline import (
    combine_labels_step, enclosure_step, labels_step, settlement_step, straight_distance_step,
    surface_distance_step, vegetation_patches_step,
)


@pytest.fixture
def layers(tmp_path):
    """Built, barrier and vegetation (classes 1 and 4) masks from CLASSES,
    with class 4 replaced by water (14) in one cell to give a barrier."""
    classes = CLASSES.copy()
    classes[3, 0] = 14
    lcm = write_bands(tmp_path / "lcm.tif", {"class": classes, "probability": classes, "purity": classes},
                      GRID, "uint8", 0)
    paths = {
        name: mask_step(lcm, codes, name, tmp_path / "layers" / f"{name}.tif", TAGS)
        for name, codes in {"built": [20, 21], "barrier": [14], "veg": [1, 4]}.items()
    }
    return lcm, paths


def read_one(path):
    bands, grid = read_bands(path)
    (name, array), = bands.items()
    return name, array, grid


def test_distance_steps_equal_the_direct_calls(tmp_path, layers):
    _, paths = layers
    veg, built = read_one(paths["veg"])[1], read_one(paths["built"])[1]
    barrier = read_one(paths["barrier"])[1]

    surface = surface_distance_step(paths["veg"], paths["barrier"], 60, "veg", tmp_path / "s.tif", TAGS)
    straight = straight_distance_step(paths["built"], "built", tmp_path / "d.tif", TAGS)

    name, array, _ = read_one(surface)
    assert name == "veg"
    np.testing.assert_array_equal(array, surface_distance(veg, barrier, 25, 60))
    assert np.isinf(array).any()  # beyond the 60 m cap
    name, array, _ = read_one(straight)
    assert name == "built"
    np.testing.assert_array_equal(array, straight_distance(built, 25))


def test_focal_steps_equal_the_direct_calls(tmp_path, layers):
    from ukrui.focal import focal_share, focal_valid_fraction, focal_window
    from ukrui.pipeline import focal_share_step, focal_valid_fraction_step

    _, paths = layers
    veg = read_one(paths["veg"])[1]
    # 25 m radius at 25 m cells: the centre cell and its 4 rook neighbours.
    window = focal_window(25, 25)

    share = focal_share_step(paths["veg"], 25, "veg__r25m", tmp_path / "f.tif", TAGS)
    fraction = focal_valid_fraction_step(paths["veg"], 25, "r25m", tmp_path / "v.tif", TAGS)

    name, array, _ = read_one(share)
    assert name == "veg__r25m"
    assert array.dtype == np.float32
    np.testing.assert_array_equal(array, focal_share(veg, window))
    assert np.isnan(array[2:, 3]).all()  # NoData cells (class 0)
    name, array, _ = read_one(fraction)
    assert name == "r25m"
    np.testing.assert_array_equal(array, focal_valid_fraction(veg, window))
    # Top-left corner: 2 of its 5 window cells lie beyond the raster edge.
    assert array[0, 0] == pytest.approx(3 / 5)


def test_edge_step_equals_the_direct_call(tmp_path, layers):
    from ukrui.edges import urban_edge
    from ukrui.pipeline import edge_step

    _, paths = layers
    built = read_one(paths["built"])[1]
    settlement = settlement_step(paths["built"], 0, "settlement_0ha", tmp_path / "s.tif", TAGS)
    _, area = vegetation_patches_step(paths["veg"], "veg", tmp_path / "ids.tif", tmp_path / "area.tif", TAGS)

    sides, largest = edge_step(settlement, area, "veg__settlement_0ha", tmp_path / "sides.tif",
                               tmp_path / "largest.tif", TAGS)

    expected_sides, expected_largest = urban_edge(built, read_one(area)[1])
    name, array, _ = read_one(sides)
    assert name == "veg__settlement_0ha"
    np.testing.assert_array_equal(array, expected_sides)
    assert array[array != 255].sum() > 0  # the fixture has built cells beside vegetation
    np.testing.assert_array_equal(read_one(largest)[1], expected_largest)


def test_settlement_patch_enclosure_and_label_steps_equal_the_direct_calls(tmp_path, layers):
    lcm, paths = layers
    veg, built = read_one(paths["veg"])[1], read_one(paths["built"])[1]
    barrier = read_one(paths["barrier"])[1]
    classes = read_bands(lcm, ["class"])[0]["class"]

    settlement = settlement_step(paths["built"], 0.3, "settlement_0.3ha", tmp_path / "set.tif", TAGS)
    ids_path, area_path = vegetation_patches_step(paths["veg"], "veg", tmp_path / "ids.tif", tmp_path / "area.tif", TAGS)
    enclosure = enclosure_step(ids_path, settlement, paths["barrier"], "veg__settlement_0.3ha", tmp_path / "e.tif", TAGS)
    groups = {"woodland": [1], "grass": [4]}
    labels = labels_step(ids_path, lcm, groups, tmp_path / "labels" / "veg.csv")

    expected_settlement = settlement_mask(built, 0.3, GRID.cell_area_ha)
    ids, n = patch_ids(veg)
    np.testing.assert_array_equal(read_one(settlement)[1], expected_settlement)
    name, written_ids, _ = read_one(ids_path)
    assert name == "veg" and written_ids.dtype == np.uint32
    np.testing.assert_array_equal(written_ids, ids)
    with rasterio.open(ids_path) as src:
        assert src.nodata == 0
    np.testing.assert_array_equal(read_one(area_path)[1], patch_area(ids, n, GRID.cell_area_ha))
    name, array, _ = read_one(enclosure)
    assert name == "veg__settlement_0.3ha"
    np.testing.assert_array_equal(array, vegetation_enclosure(ids, n, expected_settlement, barrier))
    pd.testing.assert_frame_equal(pd.read_csv(labels), patch_class_shares(ids, n, classes, groups), check_dtype=False)

    combined = pd.read_csv(combine_labels_step({"veg": labels, "veg2": labels}, tmp_path / "all.csv"))
    assert list(combined.columns) == ["composite", "patch_id", "woodland", "grass"]
    assert combined["composite"].tolist() == ["veg"] * n + ["veg2"] * n


def test_composition_step_equals_the_direct_call(tmp_path):
    from ukrui.pipeline import composition_step
    from ukrui.zonal import zone_composition

    lcm = write_lcm(tmp_path / "lcm.tif")
    zones = frame((0, 0, 50, 100), (50, 0, 100, 100), LSOA21CD=["left", "right"])
    zones_path = tmp_path / "zones_py.gpkg"
    zones.to_file(zones_path, layer="zones")
    codes = list(range(1, 22))
    groups = {"veg": [1, 4], "built": [20, 21], "other": [c for c in codes if c not in (1, 4, 20, 21)]}
    composites = {"cmp_veg": [1, 4]}

    path = composition_step(lcm, zones_path, "LSOA21CD", codes, groups, composites, tmp_path / "out" / "zc.csv")

    expected = zone_composition(lcm, gpd.read_file(zones_path, layer="zones"), "LSOA21CD", codes, groups, composites)
    pd.testing.assert_frame_equal(pd.read_csv(path), expected, check_dtype=False)


def test_roads_step_writes_relabelled_built_and_road_masks(tmp_path):
    from shapely.geometry import LineString
    from ukrui.pipeline import roads_step
    from ukrui.roads import centreline_distance, read_road_links, relabel_built, road_footprint

    # 6 x 12 grid: a motorway along row 2 through a strip of built land, with
    # a built block (settlement) at the left end.
    grid = Grid(12, 6, Affine(25, 0, 0, 0, -25, 150), CRS.from_epsg(27700))
    built = np.zeros((6, 12), np.uint8)
    built[1:4, :] = 1
    built[0:6, 0:3] = 1
    built[5, 11] = 255
    built_path = write_bands(tmp_path / "built.tif", {"built": built}, grid, "uint8", 255)
    tiles = tmp_path / "tiles"
    tiles.mkdir()
    gpd.GeoDataFrame({"class": ["Motorway"], "formOfWay": ["Collapsed Dual Carriageway"], "structure": [None]},
                     geometry=[LineString([(0, 87.5), (300, 87.5)])], crs=27700).to_file(tiles / "TQ_RoadLink.shp")
    selection = {"Motorway": None}

    built_file, road_file = roads_step(built_path, tiles, "*_RoadLink.shp", selection, 25, 50, 50, 0.9,
                                       tmp_path / "out_built.tif", tmp_path / "out_road.tif", TAGS)

    links = read_road_links(tiles, (0, 0, 300, 150), selection)
    expected = relabel_built(built, road_footprint(links, grid, 25), centreline_distance(links, grid), 25, 50, 50, 0.9)
    name, out_built, _ = read_one(built_file)
    assert name == "built"
    np.testing.assert_array_equal(out_built, expected["built"])
    np.testing.assert_array_equal(read_one(road_file)[1], expected["road"])
    assert (expected["road"] == 1).sum() > 0  # the strip east of the block is road
    assert out_built[5, 11] == 255
