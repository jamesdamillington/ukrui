"""Tests for src/ukrui/pipeline.py: each Snakemake step on small files.
Grids are 4 x 4 cells of 25 m on British National Grid, x and y 0-100."""

from dataclasses import replace

import geopandas as gpd
import pytest
import numpy as np
import rasterio
from affine import Affine
from rasterio.crs import CRS
from shapely.geometry import box

from ukrui.io import Grid, read_bands, read_grid, write_bands
from ukrui.pipeline import clip_step, mask_step, square_zones_step, stack_step, study_area_step, zones_step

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


def test_square_zones_step_writes_clipped_and_whole_squares(tmp_path):
    lcm = write_lcm(tmp_path / "lcm.tif")  # 4 x 4 cells of 25 m from (0, 0) to (100, 100)
    boundaries = tmp_path / "area.gpkg"
    frame((0, 0, 100, 75), name=["a"]).to_file(boundaries)  # the bottom three quarters
    area = study_area_step(boundaries, 10, tmp_path / "study_area.gpkg")

    output = square_zones_step(area, 50, "bng_ref", lcm, tmp_path / "zones" / "sq50.gpkg")
    zones = gpd.read_file(output, layer="zones")
    squares = gpd.read_file(output, layer="squares")
    # 50 m squares: two columns, two rows; the top row is cut at y = 75.
    assert zones[["easting", "northing"]].values.tolist() == [[0, 0], [50, 0], [0, 50], [50, 50]]
    assert zones["area_ha"].round(6).tolist() == [0.25, 0.25, 0.125, 0.125]  # 50 x 50 m = 0.25 ha; top row half
    assert zones["bng_ref"].tolist()[0] == "SV000000SW"  # 100 m square SV000000 at the grid origin, its SW quarter
    assert (squares.area == 2_500).all()  # the map layer holds the whole squares
    assert squares["bng_ref"].tolist() == zones["bng_ref"].tolist()
    with pytest.raises(ValueError, match="whole 25 m cells"):
        square_zones_step(area, 60, "bng_ref", lcm, tmp_path / "zones" / "sq60.gpkg")  # 2.4 cells a side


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
from ukrui.islands import vegetation_enclosure
from ukrui.patches import patch_area, patch_class_shares, patch_ids
from ukrui.settlements import settlement_mask
from ukrui.pipeline import (
    combine_labels_step, enclosure_step, labels_step, settlement_step, straight_distance_step,
    surface_distance_step, vegetation_patches_step, large_patch_distance_step, island_distance_step,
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


def test_large_patch_distance_step_measures_to_large_patches_only(tmp_path):
    # Settlement-side cell at column 0, a one-cell patch at column 1, a
    # 50 ha patch from column 4: distance to it is 100 m, not 25 m.
    grid = Grid(6, 2, Affine(25, 0, 0, 0, -25, 50), CRS.from_epsg(27700))
    shape = (grid.height, grid.width)
    vegetation = np.zeros(shape, np.uint8)
    vegetation[:, 1] = 1
    vegetation[:, 4:] = 1
    area = np.full(shape, np.nan, np.float32)
    area[:, 1] = 0.0625
    area[:, 4:] = 50
    paths = {}
    for name, array, dtype, nodata in [("veg", vegetation, "uint8", 255), ("area", area, "float32", None),
                                       ("barrier", np.zeros(shape, np.uint8), "uint8", 255)]:
        paths[name] = write_bands(tmp_path / f"{name}.tif", {name: array}, grid, dtype, nodata, tags=TAGS)
    output = large_patch_distance_step(paths["veg"], paths["area"], paths["barrier"], 50, 500,
                                       "veg__patch_50ha", tmp_path / "d.tif", TAGS)
    name, array, _ = read_one(output)
    assert name == "veg__patch_50ha"
    assert array[0, 0] == 100
    assert array[0, 4] == 0


def test_island_distance_step_measures_to_island_patches_of_the_set_only(tmp_path):
    # Settlement-side cell at column 0, patch 1 (not an island) at column 1,
    # patch 2 (an island) from column 4: distance to islands is 100 m.
    grid = Grid(6, 2, Affine(25, 0, 0, 0, -25, 50), CRS.from_epsg(27700))
    shape = (grid.height, grid.width)
    vegetation = np.zeros(shape, np.uint8)
    vegetation[:, 1] = 1
    vegetation[:, 4:] = 1
    ids = np.full(shape, np.nan, np.float32)
    ids[:, 1] = 1
    ids[:, 4:] = 2
    paths = {}
    for name, array, dtype, nodata in [("veg", vegetation, "uint8", 255), ("ids", ids, "float32", None),
                                       ("barrier", np.zeros(shape, np.uint8), "uint8", 255)]:
        paths[name] = write_bands(tmp_path / f"{name}.tif", {name: array}, grid, dtype, nodata, tags=TAGS)
    sides = pd.DataFrame({
        "composite": "veg", "min_settlement_ha": 5, "patch_id": [1, 2], "area_ha": [0.125, 0.25],
        "settlement_sides": [1, 8], "minor_built_sides": 0, "other_sides": [5, 0], "road_vegetation_sides": 0,
        "barrier_sides": 0,
    })
    paths["sides"] = tmp_path / "sides.csv"
    sides.to_csv(paths["sides"], index=False)
    output = island_distance_step(paths["veg"], paths["ids"], paths["sides"], None, paths["barrier"], "veg", 5,
                                  0.75, 0, 2000, 500, "veg__enc0.75", tmp_path / "d.tif", TAGS)
    name, array, _ = read_one(output)
    assert name == "veg__enc0.75"
    assert array[0, 0] == 100
    assert array[0, 4] == 0
    # A stricter maximum size leaves no island: nothing in reach.
    output = island_distance_step(paths["veg"], paths["ids"], paths["sides"], None, paths["barrier"], "veg", 5,
                                  0.75, 0, 0.1, 500, "veg__max", tmp_path / "d2.tif", TAGS)
    assert np.isinf(read_one(output)[1][0, 0])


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
    from ukrui.edges import touching_patch_id, urban_edge
    from ukrui.pipeline import edge_step

    _, paths = layers
    built = read_one(paths["built"])[1]
    settlement = settlement_step(paths["built"], 0, "settlement_0ha", tmp_path / "s.tif", TAGS)
    ids, area = vegetation_patches_step(paths["veg"], "veg", tmp_path / "ids.tif", tmp_path / "area.tif", TAGS)

    sides, largest, patch_id = edge_step(settlement, area, ids, "veg__settlement_0ha", tmp_path / "sides.tif",
                                         tmp_path / "largest.tif", tmp_path / "patch_id.tif", TAGS)

    expected_sides, expected_largest = urban_edge(built, read_one(area)[1])
    expected_id = touching_patch_id(built, read_one(area)[1], read_one(ids)[1].astype(np.int32))
    np.testing.assert_array_equal(read_one(patch_id)[1], expected_id)
    assert read_one(patch_id)[1].max() > 0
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


def test_road_lines_enter_barrier_leave_vegetation_and_leave_settlement_after_the_size_filter(tmp_path):
    from shapely.geometry import LineString
    from ukrui.pipeline import road_lines_step, settlement_area_step, settlement_step, vegetation_patches_step

    # 6 x 8 grid: vegetation (1) on the left, built (20) on the right, NoData
    # in one corner. A motorway runs down column 2 (through vegetation) and
    # down column 6 (through the built block), joined across row 0.
    grid = Grid(8, 6, Affine(25, 0, 0, 0, -25, 150), CRS.from_epsg(27700))
    classes = np.ones((6, 8), np.uint8)
    classes[:, 5:] = 20
    classes[5, 0] = 0
    lcm = write_bands(tmp_path / "lcm.tif", {"class": classes, "probability": classes, "purity": classes},
                      grid, "uint8", 0)
    tiles = tmp_path / "tiles"
    tiles.mkdir()
    gpd.GeoDataFrame({"class": ["Motorway"], "formOfWay": ["Collapsed Dual Carriageway"], "structure": [None]},
                     geometry=[LineString([(62.5, 0), (62.5, 137.5), (162.5, 137.5), (162.5, 0)])],
                     crs=27700).to_file(tiles / "TQ_RoadLink.shp")

    built = mask_step(lcm, [20], "built", tmp_path / "built.tif", TAGS)
    lines_path = road_lines_step(built, tiles, "*_RoadLink.shp", {"Motorway": None}, tmp_path / "lines.tif", TAGS)
    name, lines, _ = read_one(lines_path)
    assert name == "barrier_line"
    assert lines[1:, 2].tolist() == [1] * 5 and lines[1:, 6].tolist() == [1] * 5
    assert lines[5, 0] == 255 and lines[3, 0] == 0

    barrier = read_one(mask_step(lcm, [14], "barrier", tmp_path / "barrier.tif", TAGS, lines_path, "in"))[1]
    veg = read_one(mask_step(lcm, [1], "veg", tmp_path / "veg.tif", TAGS, lines_path, "out"))[1]
    np.testing.assert_array_equal(barrier == 1, lines == 1)
    assert not ((veg == 1) & (lines == 1)).any()
    assert veg[5, 0] == 255

    # The built block (3 x 6 cells = 1.125 ha) passes a 1 ha minimum before
    # the line's 7 built cells (column 6 and cell (0, 5)) are taken out;
    # 11 cells remain (0.69 ha), none of them barrier.
    settlement = read_one(settlement_step(built, 1, "s", tmp_path / "s.tif", TAGS, road_lines_path=lines_path))[1]
    assert (settlement == 1).sum() == 18 - 7
    assert not ((settlement == 1) & (barrier == 1)).any()

    # Settlement patch area is that of the whole block before the line is
    # taken out (1.125 ha, so the 1 ha settlement keeps its size), on the
    # remaining built cells only; line cells and other cells are NaN.
    area_path = settlement_area_step(built, "area_ha", tmp_path / "area_ha.tif", TAGS, road_lines_path=lines_path)
    name, area, _ = read_one(area_path)
    assert name == "area_ha" and area.dtype == np.float32
    np.testing.assert_allclose(area[settlement == 1], 1.125)
    assert np.isnan(area[settlement != 1]).all()

    # The line splits the vegetation: columns 0-1, and columns 3-4 below the
    # line's top run (row 0), which built land closes on the right.
    ids_path, _ = vegetation_patches_step(tmp_path / "veg.tif", "veg", tmp_path / "ids.tif", tmp_path / "a.tif",
                                          TAGS, barrier_path=tmp_path / "barrier.tif")
    assert read_one(ids_path)[1].max() == 2


def test_vegetation_patches_step_applies_the_corner_rule_with_a_barrier(tmp_path):
    from ukrui.pipeline import vegetation_patches_step

    grid = Grid(4, 4, Affine(25, 0, 0, 0, -25, 100), CRS.from_epsg(27700))
    road = np.eye(4, dtype=np.uint8)
    road[3, 3] = 255  # NoData counts as barrier when nodata_barrier
    veg = (road == 0).astype(np.uint8)
    veg[3, 3] = 255
    veg_path = write_bands(tmp_path / "veg.tif", {"veg": veg}, grid, "uint8", 255)
    barrier_path = write_bands(tmp_path / "barrier.tif", {"barrier": road}, grid, "uint8", 255)

    def n_patches(**options):
        ids, _ = vegetation_patches_step(veg_path, "veg", tmp_path / "ids.tif", tmp_path / "a.tif", TAGS, **options)
        return read_one(ids)[1].max()

    assert n_patches() == 1
    assert n_patches(barrier_path=barrier_path) == 2
    # The NoData cell (3, 3) is a side cell of the corner link (2, 3)-(3, 2)
    # with (2, 2): without nodata_barrier that corner stays open.
    assert n_patches(barrier_path=barrier_path, nodata_barrier=False) == 1


def test_enclosure_step_writes_the_island_table(tmp_path, layers):
    import pandas as pd
    from ukrui.islands import perimeter_sides_by_id
    from ukrui.pipeline import concat_tables_step, enclosure_step, settlement_step, vegetation_patches_step

    _, paths = layers
    settlement = settlement_step(paths["built"], 0, "s", tmp_path / "s.tif", TAGS)
    ids_path, _ = vegetation_patches_step(paths["veg"], "veg", tmp_path / "ids.tif", tmp_path / "area.tif", TAGS)
    tables = []
    for composite in ("veg", "veg_copy"):
        table = tmp_path / f"{composite}.csv"
        enclosure_step(ids_path, settlement, paths["barrier"], "veg__s", tmp_path / f"{composite}.tif", TAGS,
                       sides_output=table, table_columns={"composite": composite, "min_settlement_ha": 0.0})
        tables.append(table)

    one = pd.read_csv(tables[0])
    ids = read_one(ids_path)[1].astype(np.int32)
    n = int(ids.max())
    sides = perimeter_sides_by_id(ids, n, read_one(settlement)[1], read_one(paths["barrier"])[1])
    assert list(one.columns) == ["composite", "min_settlement_ha", "patch_id", "area_ha", "settlement_sides",
                                 "minor_built_sides", "other_sides", "barrier_sides", "road_vegetation_sides"]
    assert one["patch_id"].tolist() == list(range(1, n + 1))
    np.testing.assert_array_equal(one["settlement_sides"], sides["settlement"][1:])
    np.testing.assert_array_equal(one["barrier_sides"], sides["barrier"][1:])
    assert one["area_ha"].sum() == pytest.approx((ids > 0).sum() * 0.0625)
    # The enclosure raster agrees with the table.
    enclosure = read_one(tmp_path / "veg.tif")[1]
    first = one.iloc[0]
    expected = first["settlement_sides"] / (first["settlement_sides"] + first["other_sides"])
    assert enclosure[ids == 1][0] == pytest.approx(expected)

    both = pd.read_csv(concat_tables_step(tables, tmp_path / "all.csv"))
    assert len(both) == 2 * n and set(both["composite"]) == {"veg", "veg_copy"}


def test_enclosure_step_counts_road_sides_by_what_lies_across(tmp_path, layers):
    import pandas as pd
    from ukrui.islands import enclosure_from_sides, perimeter_sides_by_id
    from ukrui.pipeline import enclosure_step, settlement_step, vegetation_patches_step

    _, paths = layers
    settlement = settlement_step(paths["built"], 0, "s", tmp_path / "s.tif", TAGS)
    ids_path, _ = vegetation_patches_step(paths["veg"], "veg", tmp_path / "ids.tif", tmp_path / "area.tif", TAGS)
    # The barrier layer stands in for a road layer.
    table = tmp_path / "t.csv"
    enclosure_step(ids_path, settlement, paths["barrier"], "veg__s", tmp_path / "e.tif", TAGS,
                   sides_output=table, road_paths=[paths["barrier"]], road_across_m=50,
                   pairs_output=tmp_path / "pairs.csv", table_columns={"composite": "veg"})
    ids = read_one(ids_path)[1].astype(np.int32)
    barrier = read_one(paths["barrier"])[1]
    across_cells = int(50 // GRID.cell_size)
    expected = perimeter_sides_by_id(ids, int(ids.max()), read_one(settlement)[1], barrier,
                                     road_mask=barrier, road_across_cells=across_cells)
    got = pd.read_csv(table)
    pairs = pd.read_csv(tmp_path / "pairs.csv")
    assert list(pairs.columns) == ["composite", "patch_id", "across_patch_id", "sides"]
    assert pairs["sides"].sum() == got["road_vegetation_sides"].sum()
    for name in ("settlement", "other", "barrier", "road_vegetation"):
        np.testing.assert_array_equal(got[f"{name}_sides"], expected[name][1:])
    enclosure = read_one(tmp_path / "e.tif")[1]
    np.testing.assert_allclose(enclosure[ids == 1][0], enclosure_from_sides(expected)[1])


def test_patch_areas_step_writes_a_long_table_with_the_composite(tmp_path):
    import pandas as pd
    from ukrui.pipeline import patch_areas_step

    ids = np.array([[1, 1, 0, 2]] * 4, dtype=np.uint32)
    ids_path = write_bands(tmp_path / "ids.tif", {"veg": ids}, GRID, "uint32", 0)
    zones_path = tmp_path / "zones.gpkg"
    frame((0, 0, 50, 100), (50, 0, 100, 100), LSOA21CD=["a", "b"]).to_file(zones_path, layer="zones")

    table = pd.read_csv(patch_areas_step(ids_path, zones_path, "LSOA21CD", "veg", tmp_path / "areas.csv"))

    assert list(table.columns) == ["composite", "LSOA21CD", "patch_id", "area_ha"]
    assert set(table["composite"]) == {"veg"}
    area = {(z, p): a for z, p, a in table[["LSOA21CD", "patch_id", "area_ha"]].itertuples(index=False)}
    assert area == pytest.approx({("a", 1): 8 * 0.0625, ("b", 2): 4 * 0.0625})


def zone_table_layers(tmp_path):
    """One settlement patch (column 0, 30 ha) facing vegetation patch 5; zones
    a (columns 0-1) and b (columns 2-3, no settlement)."""
    sides = np.array([[1, 0, 0, 0]] * 4, dtype=np.uint8)
    ids = np.array([[5, 0, 0, 0]] * 4, dtype=np.int32)
    area = np.array([[30, np.nan, np.nan, np.nan]] * 4, dtype=np.float32)
    distance = np.array([[10, np.inf, np.inf, np.inf]] * 4, dtype=np.float32)
    zones_path = tmp_path / "zones.gpkg"
    frame((0, 0, 50, 100), (50, 0, 100, 100), LSOA21CD=["a", "b"]).to_file(zones_path, layer="zones")
    return {
        "sides": write_bands(tmp_path / "sides.tif", {"s": sides}, GRID, "uint8", 255),
        "ids": write_bands(tmp_path / "ids.tif", {"s": ids}, GRID, "int32", 0),
        "area": write_bands(tmp_path / "area.tif", {"a": area}, GRID, "float32", None),
        "distance": write_bands(tmp_path / "distance.tif", {"d": distance}, GRID, "float32", None),
        "zones": zones_path,
    }


def test_zone_edge_step_writes_edge_per_facing_patch_with_the_composite(tmp_path):
    import pandas as pd
    from ukrui.pipeline import zone_edge_step

    f = zone_table_layers(tmp_path)
    table = pd.read_csv(zone_edge_step(f["sides"], f["ids"], f["area"], f["zones"], "LSOA21CD", "veg", [20, 50],
                                       tmp_path / "edge.csv"))

    assert list(table.columns) == ["composite", "LSOA21CD", "min_settlement_ha", "patch_id", "edge_m"]
    assert table.to_dict("records") == [
        {"composite": "veg", "LSOA21CD": "a", "min_settlement_ha": 20, "patch_id": 5, "edge_m": pytest.approx(100)}]


def test_zone_settlement_area_step_writes_every_zone_and_s(tmp_path):
    import pandas as pd
    from ukrui.pipeline import zone_settlement_area_step

    f = zone_table_layers(tmp_path)
    table = pd.read_csv(zone_settlement_area_step(f["area"], f["zones"], "LSOA21CD", [20, 50],
                                                  tmp_path / "settlement.csv"))

    assert len(table) == 4
    assert table.set_index(["LSOA21CD", "min_settlement_ha"]).loc[("a", 20), "settlement_ha"] == pytest.approx(0.25)


def test_zone_classic_step_writes_levels_with_the_composite(tmp_path):
    import pandas as pd
    from ukrui.pipeline import zone_classic_step

    f = zone_table_layers(tmp_path)
    table = pd.read_csv(zone_classic_step(f["area"], [f["distance"]], [0], f["zones"], "LSOA21CD", "veg",
                                          [25, 100], [20], tmp_path / "classic.csv"))

    assert list(table.columns) == ["composite", "LSOA21CD", "min_settlement_ha", "reach_m", "large_patch_ha",
                                   "settlement_ha"]
    assert table["settlement_ha"].tolist() == pytest.approx([0.25, 0.25])  # within 25 m and 100 m


def test_isolation_step_writes_distance_to_a_town_on_small_settlement_cells(tmp_path):
    from ukrui.pipeline import isolation_step

    # 25 m cells (0.0625 ha): a 1-cell hamlet at column 0 and a 4-cell
    # "town" (0.25 ha) at columns 2-3, rows 0-3 of column 3 only.
    built = np.zeros((4, 4), dtype=np.uint8)
    built[0, 0] = 1
    built[:, 3] = 1
    built_path = write_bands(tmp_path / "built.tif", {"built": built}, GRID, "uint8", 255)

    path = isolation_step(built_path, min_ha=0.0625, small_ha=0.1, town_ha=0.25, layer="town_0.25ha",
                          output=tmp_path / "town.tif", tags=TAGS)

    distance = read_bands(path)[0]["town_0.25ha"]
    assert distance[0, 0] == pytest.approx(75)  # cell centres 3 columns apart
    assert np.isnan(distance[:, 3]).all()       # the town itself
    assert np.isnan(distance[1, 0])             # open land


def test_edge_ratio_step_writes_one_radius(tmp_path):
    from ukrui.pipeline import edge_ratio_step

    settlement = np.array([[1, 1, 0, 0]] * 4, dtype=np.uint8)
    vegetation = 1 - settlement
    s_path = write_bands(tmp_path / "s.tif", {"s": settlement}, GRID, "uint8", 255)
    v_path = write_bands(tmp_path / "v.tif", {"v": vegetation}, GRID, "uint8", 255)

    path = edge_ratio_step(s_path, v_path, radius_m=50, layer="veg__r50m", output=tmp_path / "ratio.tif",
                           tags=TAGS)

    ratio = read_bands(path)[0]["veg__r50m"]
    assert ratio.dtype == np.float32
    assert ratio[1, 1] > 0  # a straight edge runs through the window


def test_surface_nearest_step_writes_the_nearest_target_cell_index(tmp_path):
    from ukrui.pipeline import surface_nearest_step

    target = np.zeros((4, 4), dtype=np.uint8)
    target[0, 0] = 1
    target[3, 3] = 255
    barrier = np.zeros((4, 4), dtype=np.uint8)
    t_path = write_bands(tmp_path / "t.tif", {"t": target}, GRID, "uint8", 255)
    b_path = write_bands(tmp_path / "b.tif", {"b": barrier}, GRID, "uint8", 255)

    path = surface_nearest_step(t_path, b_path, max_distance_m=50, layer="settlement_0.4ha",
                                output=tmp_path / "nearest.tif", tags=TAGS)

    nearest = read_bands(path)[0]["settlement_0.4ha"]
    assert nearest[0, 2] == 0 and nearest[1, 1] == 0  # 50 m and 35 m from cell (0, 0)
    assert nearest[2, 2] == -1                        # 71 m: beyond the cap
    with rasterio.open(path) as src:
        assert src.dtypes[0] == "int32" and src.nodata == -1


def write_level_inputs(tmp_path):
    """The synthetic level-table inputs of test_levels as layer files, the
    island table (patch 1 an island under enclosure 0.7 and 0.75, not 0.8)
    and one zone."""
    from shapely.geometry import box
    from test_levels import synthetic_inputs

    arrays, grid = synthetic_inputs()
    paths = {}
    for key, array in arrays.items():
        dtype = {"int32": "int32", "uint8": "uint8"}.get(str(array.dtype), "float32")
        nodata = {"int32": -1, "uint8": 255}.get(dtype)
        paths[key] = write_bands(tmp_path / f"{key}.tif", {key: array.astype(dtype)}, grid, dtype, nodata, tags=TAGS)
    island = paths.pop("island_1")
    sets = {(0.7, 0, 2000): island, (0.75, 0, 2000): island, (0.8, 0, 2000): island}
    sides = tmp_path / "sides.csv"
    pd.DataFrame({"composite": ["veg"], "min_settlement_ha": [5], "patch_id": [1], "area_ha": [1.0],
                  "settlement_sides": [3], "other_sides": [1], "barrier_sides": [0]}).to_csv(sides, index=False)
    zones = gpd.GeoDataFrame({"LSOA21CD": ["z0"]}, geometry=[box(0, 0, grid.width * 25, grid.height * 25)],
                             crs=27700)
    zones.to_file(tmp_path / "zones.gpkg", layer="zones")
    return paths, sets, sides, tmp_path / "zones.gpkg"


def test_level_steps_write_codes_lookup_and_table_and_share_columns_between_identical_island_sets(tmp_path):
    from ukrui.levels import LevelSpec
    from ukrui.pipeline import level_codes_step, zone_level_table_step
    from test_levels import SPEC, two_step_table

    paths, sets, sides, zones = write_level_inputs(tmp_path)
    spec = LevelSpec(**{**SPEC.__dict__, "n_island_sets": 0})
    out = tmp_path / "out"
    # 256 rows per strip: the 12-row raster is one strip.
    codes = level_codes_step(paths, sets, sides, None, "veg", 5, spec, 256, out / "veg.tif",
                             out / "veg__lookup.parquet", out / "veg__island_sets.csv", TAGS)
    output = zone_level_table_step(codes, out / "veg__lookup.parquet", "veg", zones, "LSOA21CD",
                                   out / "veg.parquet")
    table = pd.read_parquet(output)
    island_sets = pd.read_csv(out / "veg__island_sets.csv")
    # Enclosure 3/4 = 0.75: an island at 0.7 and 0.75 (one column), not at 0.8.
    assert island_sets.set_index("enclosure_min")["island_set"].to_dict() == {0.7: 1, 0.75: 1, 0.8: 2}
    assert {"island_1", "island_2", "in_island_2"} <= set(table.columns)
    assert "island_3" not in table.columns
    assert table["composite"].eq("veg").all()
    assert set(table["kind"]) == {"settlement", "vegetation"}
    with rasterio.open(codes) as src:
        assert (src.dtypes[0], src.nodata) == ("uint32", 0)  # codes, 0 for cells not summarised
        assert src.tags()["RUN"] == TAGS["RUN"]               # provenance tags kept
        coded = src.read(1)
    lookup = pd.read_parquet(out / "veg__lookup.parquet")
    assert set(np.unique(coded[coded > 0])) == set(lookup["code"])  # every code in the raster is looked up
    # The same table as the in-memory functions on the same inputs: the steps
    # only add file reading and writing.
    arrays = {key: read_bands(path)[0][key] for key, path in paths.items()}
    arrays["island_1"] = read_bands(sets[(0.7, 0, 2000)])[0]["island_1"]
    arrays["island_2"] = arrays["island_1"]  # set 2 reads the same synthetic layer
    expected, expected_codes, _ = two_step_table(arrays, read_grid(codes), gpd.read_file(zones, layer="zones"),
                                                 replace(spec, n_island_sets=2), 256, id_field="LSOA21CD",
                                                 enclosing_ha=5)
    pd.testing.assert_frame_equal(table.drop(columns="composite"), expected)
    assert np.array_equal(coded, expected_codes)  # the same code in every cell


def test_level_codes_step_refuses_strips_that_do_not_fill_whole_tile_rows(tmp_path):
    from ukrui.levels import LevelSpec
    from ukrui.pipeline import level_codes_step
    from test_levels import SPEC

    paths, sets, sides, _ = write_level_inputs(tmp_path)
    spec = LevelSpec(**{**SPEC.__dict__, "n_island_sets": 0})
    # 5 rows per strip on a 12-row raster: the second strip would start at row 5.
    with pytest.raises(ValueError, match="multiple of 256"):
        level_codes_step(paths, sets, sides, None, "veg", 5, spec, 5, tmp_path / "c.tif", tmp_path / "l.parquet",
                         tmp_path / "s.csv", TAGS)


def river_town(tmp_path):
    """8 x 10 grid of 25 m cells (0.0625 ha): two built blocks of 8 cells
    (0.5 ha each; rows 2-5 of columns 2-3 and 6-7) either side of a river
    two cells (50 m) wide in columns 4-5, and a one-cell hamlet at (7, 0).
    The blocks sit two cells in from the raster edge, as the closing with
    border_value 0 makes no bridges within its radius of the edge."""
    grid = Grid(10, 8, Affine(25, 0, 0, 0, -25, 200), CRS.from_epsg(27700))
    built = np.zeros((8, 10), np.uint8)
    built[2:6, 2:4] = 1
    built[2:6, 6:8] = 1
    built[7, 0] = 1
    water = np.zeros((8, 10), np.uint8)
    water[:, 4:6] = 1
    built_path = write_bands(tmp_path / "built.tif", {"built": built}, grid, "uint8", 255)
    water_path = write_bands(tmp_path / "water.tif", {"water": water}, grid, "uint8", 255)
    return built_path, water_path



def test_settlement_steps_join_built_patches_across_narrow_water(tmp_path):
    from ukrui.pipeline import isolation_step, settlement_area_step, settlement_step

    built_path, water_path = river_town(tmp_path)
    bridged = {"water_path": water_path, "water_bridge_m": 100}

    # Minimum 1 ha: each block alone is 0.5 ha, so none is settlement
    # unbridged; bridged, the two blocks are one 1 ha settlement (16 cells)
    # and the river cells between them are not settlement.
    alone = read_one(settlement_step(built_path, 1, "s", tmp_path / "s0.tif", TAGS))[1]
    joined = read_one(settlement_step(built_path, 1, "s", tmp_path / "s1.tif", TAGS, **bridged))[1]
    assert (alone == 1).sum() == 0
    assert (joined == 1).sum() == 16
    assert (joined[:, 4:6] == 0).all()
    # Gap 0 is the same as no water layer.
    zero = read_one(settlement_step(built_path, 1, "s", tmp_path / "s2.tif", TAGS, water_path=water_path,
                                    water_bridge_m=0))[1]
    np.testing.assert_array_equal(zero, alone)

    # Patch area: each block's cells get 0.5 ha unbridged and 1 ha (16 x
    # 0.0625) bridged; bridges add no area and stay NaN, as other cells.
    area0 = read_one(settlement_area_step(built_path, "a", tmp_path / "a0.tif", TAGS))[1]
    area1 = read_one(settlement_area_step(built_path, "a", tmp_path / "a1.tif", TAGS, **bridged))[1]
    assert area0[2, 2] == pytest.approx(0.5) and area0[2, 7] == pytest.approx(0.5)
    assert area1[2, 2] == pytest.approx(1.0) and area1[2, 7] == pytest.approx(1.0)
    assert np.isnan(area1[:, 4:6]).all()
    assert area1[7, 0] == pytest.approx(0.0625)  # the hamlet is not joined (no water between)

    # Isolation of the hamlet from towns of at least 1 ha: no town exists
    # unbridged (Inf); bridged, the joined town is the nearest, its cell
    # (5, 2) two rows and two columns away: 2 x sqrt(2) x 25 m = 70.7 m.
    kwargs = {"min_ha": 0.0625, "small_ha": 0.1, "town_ha": 1, "layer": "t", "tags": TAGS}
    d0 = read_one(isolation_step(built_path, output=tmp_path / "i0.tif", **kwargs))[1]
    d1 = read_one(isolation_step(built_path, output=tmp_path / "i1.tif", **kwargs, **bridged))[1]
    assert np.isinf(d0[7, 0])
    assert d1[7, 0] == pytest.approx(2 * np.sqrt(2) * 25, rel=1e-6)
