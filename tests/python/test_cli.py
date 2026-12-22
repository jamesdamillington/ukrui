"""Tests for src/ukrui/cli.py: options reach the right pipeline step."""

import numpy as np
import pytest
import rasterio

from ukrui.cli import main
from ukrui.io import read_bands

from test_pipeline import river_town, write_lcm

TAGS = ["--run", "test_run", "--commit", "abc123"]


def test_mask_and_stack_commands_write_tagged_files(tmp_path):
    lcm = write_lcm(tmp_path / "lcm.tif")
    built = tmp_path / "layers" / "built_py.tif"
    arable = tmp_path / "layers" / "arable_py.tif"

    main(["mask", "--lcm", str(lcm), "--codes", "20", "21", "--layer", "built", "--output", str(built), *TAGS])
    main(["mask", "--lcm", str(lcm), "--codes", "4", "--layer", "arable", "--output", str(arable), *TAGS])
    stack = main(["stack", "--layers", f"built={built}", f"arable={arable}",
                  "--style-reference", str(tmp_path / "masks_base.tif"),
                  "--output", str(tmp_path / "masks_base_py.vrt"), *TAGS])

    bands, _ = read_bands(stack)
    assert list(bands) == ["built", "arable"]
    assert bands["built"].sum() == 6 + 2 * 255  # 6 built cells, 2 NoData
    with rasterio.open(built) as src:
        assert src.tags()["RUN"] == "test_run"
        assert src.tags()["GIT_COMMIT"] == "abc123"


def test_square_zones_command_reaches_its_step(tmp_path):
    import geopandas as gpd
    from shapely.geometry import box

    lcm = write_lcm(tmp_path / "lcm.tif")
    area = tmp_path / "study_area.gpkg"
    gpd.GeoDataFrame({"name": ["a"]}, geometry=[box(0, 0, 100, 100)], crs=27700).to_file(area, layer="study_area")
    output = main(["square-zones", "--study-area", str(area), "--size-m", "50", "--id-name", "square",
                   "--lcm", str(lcm), "--output", str(tmp_path / "sq.gpkg")])
    zones = gpd.read_file(output, layer="zones")
    assert len(zones) == 4  # 2 x 2 squares of 50 m
    assert "square" in zones.columns  # the id name given


def test_raster_steps_need_provenance_and_stack_needs_name_path_pairs(tmp_path, capsys):
    lcm = write_lcm(tmp_path / "lcm.tif")

    with pytest.raises(SystemExit):
        main(["mask", "--lcm", str(lcm), "--codes", "4", "--layer", "a", "--output", str(tmp_path / "a.tif")])
    with pytest.raises(SystemExit):
        main(["stack", "--layers", "no_equals_sign", "--style-reference", "x.tif", "--output", "s.vrt", *TAGS])
    assert "NAME=PATH" in capsys.readouterr().err


def test_labels_command_parses_groups_of_class_codes(tmp_path, capsys):
    lcm = write_lcm(tmp_path / "lcm.tif")
    ids = tmp_path / "ids.tif"
    main(["mask", "--lcm", str(lcm), "--codes", "1", "4", "--layer", "veg", "--output", str(tmp_path / "veg.tif"), *TAGS])
    main(["patches", "--mask", str(tmp_path / "veg.tif"), "--layer", "veg", "--output", str(ids),
          "--area-output", str(tmp_path / "area.tif"), *TAGS])

    labels = main(["labels", "--ids", str(ids), "--lcm", str(lcm), "--groups", "wood=1", "grass=4,5",
                   "--output", str(tmp_path / "labels.csv")])

    assert labels.read_text().splitlines()[0] == "patch_id,wood,grass"
    with pytest.raises(SystemExit):
        main(["labels", "--ids", str(ids), "--lcm", str(lcm), "--groups", "wood=a,b", "--output", "x.csv"])
    assert "NAME=CODE,CODE" in capsys.readouterr().err


def test_focal_commands_write_share_and_valid_fraction(tmp_path):
    lcm = write_lcm(tmp_path / "lcm.tif")
    urban = tmp_path / "urban.tif"
    main(["mask", "--lcm", str(lcm), "--codes", "20", "--layer", "urban", "--output", str(urban), *TAGS])

    share = main(["focal-share", "--mask", str(urban), "--radius-m", "25", "--layer", "urban__r25m",
                  "--output", str(tmp_path / "share.tif"), *TAGS])
    fraction = main(["focal-valid-fraction", "--mask", str(urban), "--radius-m", "25", "--layer", "r25m",
                     "--output", str(tmp_path / "fraction.tif"), *TAGS])

    shares, _ = read_bands(share)
    fractions, _ = read_bands(fraction)
    # Top-right cell (urban): its window holds itself, the urban cell to its
    # left and the urban cell below; 2 window cells lie beyond the edge.
    assert shares["urban__r25m"][0, 3] == pytest.approx(1.0)
    assert fractions["r25m"][0, 3] == pytest.approx(3 / 5)
    # Cell (1, 3): above and left are urban, below is NoData (left out of the
    # denominator) and right is beyond the edge, so 3 of 3 valid cells.
    assert shares["urban__r25m"][1, 3] == pytest.approx(1.0)
    # Cell (1, 2): itself, above and right urban; left woodland, below suburban.
    assert shares["urban__r25m"][1, 2] == pytest.approx(3 / 5)
    with rasterio.open(share) as src:
        assert src.tags()["RUN"] == "test_run"


def test_edge_command_writes_sides_largest_patch_and_its_id(tmp_path):
    lcm = write_lcm(tmp_path / "lcm.tif")
    for name, codes in {"built": ["20", "21"], "veg": ["1", "4"]}.items():
        main(["mask", "--lcm", str(lcm), "--codes", *codes, "--layer", name,
              "--output", str(tmp_path / f"{name}.tif"), *TAGS])
    main(["patches", "--mask", str(tmp_path / "veg.tif"), "--layer", "veg", "--output", str(tmp_path / "ids.tif"),
          "--area-output", str(tmp_path / "area.tif"), *TAGS])

    sides = main(["edge", "--settlement", str(tmp_path / "built.tif"), "--area", str(tmp_path / "area.tif"),
                  "--ids", str(tmp_path / "ids.tif"), "--layer", "veg__built", "--output", str(tmp_path / "sides.tif"),
                  "--largest-output", str(tmp_path / "largest.tif"),
                  "--patch-id-output", str(tmp_path / "patch_id.tif"), *TAGS])

    sides_bands, _ = read_bands(sides)
    largest_bands, _ = read_bands(tmp_path / "largest.tif")
    # Built cell (2, 2) (class 21) has woodland/grass (class 4) on its left.
    assert sides_bands["veg__built"][2, 2] == 1
    # The vegetation (classes 1 and 4) is one 8-cell patch: 0.5 ha.
    assert largest_bands["veg__built"][2, 2] == pytest.approx(0.5)
    # ... and that patch's id.
    ids_bands, _ = read_bands(tmp_path / "ids.tif")
    patch_id_bands, _ = read_bands(tmp_path / "patch_id.tif")
    assert patch_id_bands["veg__built"][2, 2] == ids_bands["veg"][2, 1] > 0


def test_settlement_area_command_writes_built_patch_areas(tmp_path):
    lcm = write_lcm(tmp_path / "lcm.tif")
    main(["mask", "--lcm", str(lcm), "--codes", "20", "21", "--layer", "built",
          "--output", str(tmp_path / "built.tif"), *TAGS])

    area = main(["settlement-area", "--built", str(tmp_path / "built.tif"), "--layer", "area_ha",
                 "--output", str(tmp_path / "area.tif"), *TAGS])

    bands, grid = read_bands(area)
    built, _ = read_bands(tmp_path / "built.tif")
    values = bands["area_ha"]
    # Every built cell has a positive area, a whole number of cells; others NaN.
    on_built = built["built"] == 1
    assert on_built.any() and (values[on_built] > 0).all()
    np.testing.assert_allclose(values[on_built] % grid.cell_area_ha, 0, atol=1e-6)
    assert np.isnan(values[~on_built]).all()


def test_surface_distance_command_passes_the_nodata_barrier_switch(tmp_path):
    from affine import Affine
    from rasterio.crs import CRS
    from ukrui.io import Grid, write_bands

    # Vegetation in the left column, NoData in the middle column except the
    # bottom row, built land elsewhere.
    classes = np.array([
        [1, 20, 0, 20, 20],
        [1, 20, 0, 20, 20],
        [1, 20, 20, 20, 20],
    ], dtype=np.uint8)
    grid = Grid(5, 3, Affine(25, 0, 0, 0, -25, 75), CRS.from_epsg(27700))
    lcm = write_bands(tmp_path / "lcm.tif", {"class": classes, "probability": classes, "purity": classes},
                      grid, "uint8", 0)
    veg, water = tmp_path / "veg.tif", tmp_path / "water.tif"
    main(["mask", "--lcm", str(lcm), "--codes", "1", "--layer", "veg", "--output", str(veg), *TAGS])
    main(["mask", "--lcm", str(lcm), "--codes", "13", "--layer", "water", "--output", str(water), *TAGS])

    def top_right_neighbour(switch):
        out = main(["surface-distance", "--target", str(veg), "--barrier", str(water), "--max-distance-m", "2500",
                    switch, "--block-barrier-corners", "--layer", "veg", "--output", str(tmp_path / f"{switch}.tif"), *TAGS])
        bands, _ = read_bands(out)
        return bands["veg"][0, 3]

    # Passable: 75 m straight across. Barrier: around through the bottom row.
    assert top_right_neighbour("--no-nodata-barrier") == pytest.approx(75)
    assert top_right_neighbour("--nodata-barrier") > 75


def test_roads_command_parses_the_json_selection(tmp_path):
    import geopandas as gpd
    from affine import Affine
    from rasterio.crs import CRS
    from shapely.geometry import LineString
    from ukrui.io import Grid, write_bands

    # A row of built cells along a motorway, with no settlement: all road.
    grid = Grid(8, 3, Affine(25, 0, 0, 0, -25, 75), CRS.from_epsg(27700))
    built = np.zeros((3, 8), np.uint8)
    built[1] = 1
    built_path = write_bands(tmp_path / "built.tif", {"built": built}, grid, "uint8", 255)
    gpd.GeoDataFrame({"class": ["A Road", "A Road"], "formOfWay": ["Dual Carriageway", "Single Carriageway"],
                      "structure": [None, None]},
                     geometry=[LineString([(0, 37.5), (200, 37.5)]), LineString([(0, 62.5), (200, 62.5)])],
                     crs=27700).to_file(tmp_path / "TQ_RoadLink.shp")

    def run(selection):
        out = main(["roads", "--built", str(built_path), "--tiles-dir", str(tmp_path), "--selection", selection,
                    "--footprint-half-width-m", "12", "--closing-radius-m", "50", "--ribbon-distance-m", "50",
                    "--ribbon-share", "0.9", "--output", str(tmp_path / "b.tif"),
                    "--road-output", str(tmp_path / "r.tif"), *TAGS])
        return read_bands(out)[0]["built"], read_bands(tmp_path / "r.tif")[0]["road"]

    built_out, road = run('{"A Road": ["Dual Carriageway"]}')
    assert road[1].tolist() == [1] * 8 and built_out[1].sum() == 0
    # Single carriageways only: the link on row 0 is 25 m away, so row 1 is a
    # ribbon of it. Motorways only: no link selected, so row 1 stays built.
    assert run('{"A Road": ["Single Carriageway"]}')[1][1].tolist() == [1] * 8
    built_out, road = run('{"Motorway": null}')
    assert road.sum() == 0 and built_out[1].tolist() == [1] * 8


def test_road_lines_reach_the_mask_settlement_and_patches_commands(tmp_path):
    import geopandas as gpd
    from affine import Affine
    from rasterio.crs import CRS
    from shapely.geometry import LineString
    from ukrui.io import Grid, write_bands

    # Vegetation (1) everywhere; a motorway down column 1 splits it.
    grid = Grid(4, 3, Affine(25, 0, 0, 0, -25, 75), CRS.from_epsg(27700))
    classes = np.ones((3, 4), np.uint8)
    lcm = write_bands(tmp_path / "lcm.tif", {"class": classes, "probability": classes, "purity": classes},
                      grid, "uint8", 0)
    gpd.GeoDataFrame({"class": ["Motorway"], "formOfWay": ["Slip Road"], "structure": [None]},
                     geometry=[LineString([(37.5, 0), (37.5, 75)])], crs=27700).to_file(tmp_path / "TQ_RoadLink.shp")
    p = {name: str(tmp_path / f"{name}.tif") for name in ("built", "lines", "barrier", "veg", "ids", "area", "s")}

    main(["mask", "--lcm", str(lcm), "--codes", "20", "--layer", "built", "--output", p["built"], *TAGS])
    main(["road-lines", "--reference", p["built"], "--tiles-dir", str(tmp_path), "--selection", '{"Motorway": null}',
          "--output", p["lines"], *TAGS])
    main(["mask", "--lcm", str(lcm), "--codes", "14", "--layer", "barrier", "--road-lines", p["lines"],
          "--road-lines-as", "in", "--output", p["barrier"], *TAGS])
    main(["mask", "--lcm", str(lcm), "--codes", "1", "--layer", "veg", "--road-lines", p["lines"],
          "--road-lines-as", "out", "--output", p["veg"], *TAGS])
    main(["settlement", "--built", p["built"], "--min-settlement-ha", "0", "--road-lines", p["lines"],
          "--layer", "s", "--output", p["s"], *TAGS])
    main(["patches", "--mask", p["veg"], "--corner-barrier", p["barrier"], "--no-nodata-barrier", "--layer", "veg",
          "--output", p["ids"], "--area-output", p["area"], *TAGS])

    assert read_bands(p["barrier"])[0]["barrier"][:, 1].tolist() == [1, 1, 1]
    assert read_bands(p["veg"])[0]["veg"][:, 1].tolist() == [0, 0, 0]
    assert read_bands(p["ids"])[0]["veg"].max() == 2


def test_zone_table_commands_reach_their_steps(tmp_path):
    import pandas as pd
    from test_pipeline import zone_table_layers

    f = zone_table_layers(tmp_path)
    common = ["--zones", str(f["zones"]), "--id-field", "LSOA21CD", "--min-settlement-ha", "20", "50"]
    edge = main(["zone-edge", "--sides", str(f["sides"]), "--ids", str(f["ids"]), "--settlement-area",
                 str(f["area"]), "--composite", "veg", *common, "--output", str(tmp_path / "edge.csv")])
    settlement = main(["zone-settlement-area", "--settlement-area", str(f["area"]), *common,
                       "--output", str(tmp_path / "settlement.csv")])
    classic = main(["zone-classic", "--settlement-area", str(f["area"]), "--distances", f"0={f['distance']}",
                    "--reach-m", "25", "100", "--composite", "veg", *common,
                    "--output", str(tmp_path / "classic.csv")])

    assert pd.read_csv(edge)["edge_m"].tolist() == pytest.approx([100])
    assert len(pd.read_csv(settlement)) == 4
    assert set(pd.read_csv(classic)["reach_m"]) == {25, 100}


def test_isolation_and_edge_ratio_commands_write_their_layers(tmp_path):
    from ukrui.io import write_bands
    from test_pipeline import GRID

    built = np.zeros((4, 4), dtype=np.uint8)
    built[0, 0] = 1
    built[:, 3] = 1
    built_path = write_bands(tmp_path / "built.tif", {"built": built}, GRID, "uint8", 255)
    vegetation_path = write_bands(tmp_path / "veg.tif", {"veg": 1 - built}, GRID, "uint8", 255)

    isolation = main(["isolation", "--built", str(built_path), "--min-ha", "0.0625", "--small-ha", "0.1",
                      "--town-ha", "0.25", "--layer", "town_0.25ha", "--output", str(tmp_path / "iso.tif"), *TAGS])
    ratio = main(["edge-ratio", "--settlement", str(built_path), "--vegetation", str(vegetation_path),
                  "--radius-m", "50", "--layer", "veg__r50m", "--output", str(tmp_path / "ratio.tif"), *TAGS])

    assert read_bands(isolation)[0]["town_0.25ha"][0, 0] == pytest.approx(75)
    assert read_bands(ratio)[0]["veg__r50m"].dtype == np.float32


def test_surface_nearest_command_writes_cell_indices(tmp_path):
    from ukrui.io import write_bands
    from test_pipeline import GRID

    target = np.zeros((4, 4), dtype=np.uint8)
    target[0, 0] = 1
    t_path = write_bands(tmp_path / "t.tif", {"t": target}, GRID, "uint8", 255)
    b_path = write_bands(tmp_path / "b.tif", {"b": np.zeros_like(target)}, GRID, "uint8", 255)

    path = main(["surface-nearest", "--target", str(t_path), "--barrier", str(b_path), "--max-distance-m", "100",
                 "--nodata-barrier", "--block-barrier-corners", "--layer", "s", "--output",
                 str(tmp_path / "n.tif"), *TAGS])

    assert (read_bands(path)[0]["s"][:2, :2] == 0).all()


def test_island_distance_command_reaches_its_step(tmp_path):
    import pandas as pd
    from ukrui.io import write_bands
    from test_pipeline import GRID

    vegetation = np.zeros((4, 4), dtype=np.uint8)
    vegetation[:, 3] = 1
    ids = np.where(vegetation == 1, 1, np.nan).astype(np.float32)
    paths = {name: write_bands(tmp_path / f"{name}.tif", {name: array}, GRID, dtype, nodata)
             for name, array, dtype, nodata in [("veg", vegetation, "uint8", 255), ("ids", ids, "float32", None),
                                                ("b", np.zeros_like(vegetation), "uint8", 255)]}
    sides = tmp_path / "sides.csv"
    pd.DataFrame({"composite": ["veg"], "min_settlement_ha": [5], "patch_id": [1], "area_ha": [0.25],
                  "settlement_sides": [9], "other_sides": [1], "barrier_sides": [0]}).to_csv(sides, index=False)

    path = main(["island-distance", "--vegetation", str(paths["veg"]), "--patch-ids", str(paths["ids"]),
                 "--sides", str(sides), "--barrier", str(paths["b"]), "--composite", "veg", "--settlement-ha", "5",
                 "--enclosure-min", "0.75", "--floor-min", "0", "--max-ha", "2000", "--max-distance-m", "100",
                 "--nodata-barrier", "--block-barrier-corners", "--layer", "i", "--output",
                 str(tmp_path / "i.tif"), *TAGS])

    distance = read_bands(path)[0]["i"]
    assert distance[0, 3] == 0
    assert distance[0, 0] == 3 * GRID.cell_size


def test_level_codes_and_zone_level_table_commands_reach_their_steps(tmp_path):
    import pandas as pd
    from test_pipeline import write_level_inputs

    paths, sets, sides, zones = write_level_inputs(tmp_path)
    inputs = [f"{key}={path}" for key, path in paths.items()]
    islands = [f"{e},{f},{m}={path}" for (e, f, m), path in sets.items()]
    codes = main(["level-codes", "--inputs", *inputs, "--island-layers", *islands, "--sides", str(sides),
                  "--composite", "veg", "--island-settlement-ha", "5", "--reach-m", "50", "25",
                  "--large-patch-ha", "50", "--size-ha", "20", "50", "--town-ha", "100", "200",
                  "--town-distance-m", "2000", "5000", "--nearby-ha", "100", "--nearby-distance-m", "2000",
                  "--share-min", "0.5", "0.6", "--ratio-min", "2", "--strip-rows", "256",
                  "--output", str(tmp_path / "veg.tif"), "--lookup-output", str(tmp_path / "lookup.parquet"),
                  "--sets-output", str(tmp_path / "sets.csv"), *TAGS])
    output = main(["zone-level-table", "--codes", str(codes), "--lookup", str(tmp_path / "lookup.parquet"),
                   "--composite", "veg", "--zones", str(zones), "--id-field", "LSOA21CD",
                   "--output", str(tmp_path / "veg.parquet")])

    table = pd.read_parquet(output)
    assert table["area_ha"].sum() > 0
    assert (tmp_path / "sets.csv").exists()


def test_settlement_commands_pass_water_bridging_to_the_steps(tmp_path):
    # river_town: two 0.5 ha blocks either side of a 50 m river, and a hamlet.
    built, water = (str(p) for p in river_town(tmp_path))
    bridge = ["--water", water, "--water-bridge-m", "100"]

    mask = main(["settlement", "--built", built, "--min-settlement-ha", "1", "--layer", "s", *bridge,
                 "--output", str(tmp_path / "s.tif"), *TAGS])
    area = main(["settlement-area", "--built", built, "--layer", "a", *bridge,
                 "--output", str(tmp_path / "a.tif"), *TAGS])
    town = main(["isolation", "--built", built, "--min-ha", "0.0625", "--small-ha", "0.1", "--town-ha", "1",
                 "--layer", "t", *bridge, "--output", str(tmp_path / "t.tif"), *TAGS])

    assert (read_bands(mask)[0]["s"] == 1).sum() == 16          # both blocks, joined: 1 ha
    assert read_bands(area)[0]["a"][2, 2] == pytest.approx(1.0)  # joined area, not 0.5 ha
    assert np.isfinite(read_bands(town)[0]["t"][7, 0])          # the joined town exists
