"""Tests for src/ukrui/pipeline.py: each Snakemake step on small files.
Grids are 4 x 4 cells of 25 m on British National Grid, x and y 0-100."""

import geopandas as gpd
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
