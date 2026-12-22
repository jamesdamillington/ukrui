"""Tests for src/ukrui/resources.py: estimates cover the measured peaks."""

from ukrui.resources import (
    clip_cells, clip_shape, composition_mem_mb, level_codes_mem_mb, zone_level_table_mem_mb, edge_mem_mb, zone_classic_mem_mb, zone_edge_mem_mb, focal_mem_mb, layer_mem_mb, study_area_mem_mb,
)

LONDON_SE_CELLS = 8860 * 5985
ENGLAND_CELLS = 23321 * 26489


def test_clip_cells_is_the_buffered_bounding_box_in_whole_cells():
    # 100 m x 50 m area, 10 m buffer, 25 m cells: 120 x 70 m -> 5 x 3 cells,
    # plus one row and column for a grid offset from the bounds.
    assert clip_cells((0, 0, 100, 50), 10, 25) == 6 * 4


def test_estimates_cover_the_measured_peaks():
    assert layer_mem_mb(LONDON_SE_CELLS) >= 2032      # straight distance
    assert layer_mem_mb(ENGLAND_CELLS) >= 10589       # clip
    assert focal_mem_mb(LONDON_SE_CELLS) >= 1329      # veg_seminatural at 500 m
    assert focal_mem_mb(ENGLAND_CELLS) >= 13235       # veg_seminatural at 500 m
    assert edge_mem_mb(LONDON_SE_CELLS) >= 1931       # veg_all at 1 ha, with the patch id pass
    assert edge_mem_mb(ENGLAND_CELLS) >= 22_500       # London SE per cell scaled (not yet measured)
    assert composition_mem_mb(LONDON_SE_CELLS) >= 564
    assert composition_mem_mb(ENGLAND_CELLS) >= 1948
    assert study_area_mem_mb(5_374_980) >= 7500       # London SE FRS shapefile
    assert study_area_mem_mb(29_373_932) >= 22439     # England FRS shapefile


def test_edge_estimate_lets_two_england_edge_jobs_share_the_workstation():
    assert 2 * edge_mem_mb(ENGLAND_CELLS) <= 56_000


def test_layer_estimate_lets_four_england_layers_share_the_workstation():
    assert 4 * layer_mem_mb(ENGLAND_CELLS) <= 56_000


def test_zone_table_estimates_cover_london_se_measurements():
    assert zone_edge_mem_mb(LONDON_SE_CELLS) >= 2430     # edge and settlement area tables, veg_all
    assert zone_classic_mem_mb(LONDON_SE_CELLS) >= 3290  # 4 L x 7 d x 3 S, veg_all
    assert zone_classic_mem_mb(ENGLAND_CELLS) <= 56_000  # fits the workstation's limit


def test_level_codes_estimate_covers_both_runs_and_grows_with_strip_not_raster():
    assert level_codes_mem_mb(5985, 8860, 2048, 20) >= 3683     # London SE veg_all, one-step table, measured
    assert level_codes_mem_mb(23321, 26489, 2048, 20) >= 20452  # England veg_all, one-step table, measured
    # Taller rasters cost no more per job: only a strip is held.
    assert level_codes_mem_mb(26489, 8860, 2048, 20) == level_codes_mem_mb(5985, 8860, 2048, 20)
    # A raster shorter than a strip is held whole.
    assert level_codes_mem_mb(100, 8860, 2048, 20) < level_codes_mem_mb(5985, 8860, 2048, 20)
    assert zone_level_table_mem_mb() == 8000  # flat until measured


def test_clip_shape_gives_rows_and_columns_of_the_buffered_box():
    assert clip_shape((0, 0, 100, 50), 25, 25) == (5, 7)
    assert clip_cells((0, 0, 100, 50), 25, 25) == 35
