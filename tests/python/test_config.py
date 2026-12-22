"""Tests for src/ukrui/config.py, mirroring tests/testthat/test-io.R
(read_run_config), test-lcm_classes.R and the class-set tests in
test-neighbourhood.R."""

from pathlib import Path

import pytest
import yaml

from ukrui.config import (
    LCM_CLASS_CODES,
    expand_composite_groups,
    load_run_config,
    neighbourhood_class_sets,
    resolve_zone_sets,
    run_class_sets,
    size_levels_ha,
    validate_class_groups,
)

PROJECT_CONFIG = Path(__file__).parents[2] / "config" / "config.yml"


@pytest.fixture
def test_config(tmp_path):
    """A minimal config with three runs and one class grouping."""
    path = tmp_path / "config.yml"
    path.write_text(yaml.safe_dump({
        "default_run": "run_a",
        "paths": {"derived_dir": "derived", "output_dir": "out"},
        "runs": {
            "run_a": {"lcm_year": 2022, "class_grouping": "g1", "zone_sets": ["zones"], "primary_zone_set": "zones"},
            "run_b": {"lcm_year": 2015, "class_grouping": "g1", "zone_sets": ["zones"], "primary_zone_set": "zones"},
            "run_bad": {"lcm_year": 2022, "class_grouping": "missing", "zone_sets": ["zones"],
                        "primary_zone_set": "zones"},
        },
        "zone_sets": {"zones": {"source": "polygons", "path": "zones.shp", "id_field": "zone_id"}},
        "class_groupings": {
            "g1": {"class_groups": {"a": [1, 2], "b": [3]}, "composite_groups": {"ab": ["a", "b"]}},
        },
        "neighbourhood": {"barrier_groups": ["b"], "reach_distance_m": [75, 100]},
    }))
    return path


# ---- load_run_config -----------------------------------------------------------


def test_load_run_config_uses_the_default_run_when_none_is_given(test_config):
    config = load_run_config(test_config)

    assert config["run_name"] == "run_a"
    assert config["lcm_year"] == 2022


def test_load_run_config_returns_the_requested_run_with_its_class_grouping(test_config):
    config = load_run_config(test_config, run="run_b")

    assert config["run_name"] == "run_b"
    assert config["lcm_year"] == 2015
    assert config["output_dir"] == "out"
    assert config["class_groups"] == {"a": [1, 2], "b": [3]}
    assert config["composite_groups"] == {"ab": ["a", "b"]}
    assert config["neighbourhood"]["reach_distance_m"] == [75, 100]


def test_load_run_config_carries_the_python_section_or_an_empty_one(test_config):
    assert load_run_config(test_config)["python"] == {}

    config = yaml.safe_load(test_config.read_text())
    config["python"] = {"output_suffix": "_py"}
    test_config.write_text(yaml.safe_dump(config))

    assert load_run_config(test_config)["python"] == {"output_suffix": "_py"}


def test_load_run_config_errors_on_unknown_runs_or_class_groupings(test_config):
    with pytest.raises(KeyError, match="Run 'run_z' not found"):
        load_run_config(test_config, run="run_z")
    with pytest.raises(KeyError, match="grouping 'missing' not found"):
        load_run_config(test_config, run="run_bad")


# ---- class groups and composites -----------------------------------------------


def test_valid_class_groups_are_returned_unchanged():
    groups = {"a": [1, 2], "b": [3]}
    assert validate_class_groups(groups, [1, 2, 3]) is groups


def test_class_group_validation_catches_gaps_overlaps_and_unknown_codes():
    with pytest.raises(ValueError, match=r"not in any group: \[3\]"):
        validate_class_groups({"a": [1, 2]}, [1, 2, 3])
    with pytest.raises(ValueError, match=r"more than one group: \[2\]"):
        validate_class_groups({"a": [1, 2], "b": [2, 3]}, [1, 2, 3])
    with pytest.raises(ValueError, match=r"Unknown class codes in groups: \[4\]"):
        validate_class_groups({"a": [1, 2, 3, 4]}, [1, 2, 3])


def test_composite_groups_expand_to_sorted_class_codes_and_may_overlap():
    expanded = expand_composite_groups({"ab": ["a", "b"], "bc": ["b", "c"]}, {"a": [3], "b": [1, 2], "c": [4]})

    assert expanded == {"ab": [1, 2, 3], "bc": [1, 2, 4]}


def test_composite_groups_referring_to_unknown_groups_raise_an_error():
    with pytest.raises(KeyError, match="missing"):
        expand_composite_groups({"x": ["a", "missing"]}, {"a": [1]})


# ---- neighbourhood_class_sets --------------------------------------------------

NEIGHBOURHOOD = {
    "built_composite": "built",
    "vegetation_composites": ["veg_a", "veg_b"],
    "barrier_groups": ["fresh", "salt", "mud"],
    "ember_sets": {"trees": ["wood"], "trees_heath": ["wood", "heath"]},
}
CLASS_GROUPS = {"wood": [1], "heath": [9], "fresh": [14], "salt": [13], "mud": [18], "urban": [20]}
COMPOSITES = {"built": [20], "veg_a": [1], "veg_b": [1, 9]}


def test_neighbourhood_class_sets_resolves_config_names_to_class_codes():
    sets = neighbourhood_class_sets(NEIGHBOURHOOD, CLASS_GROUPS, COMPOSITES)

    assert sets["built"] == [20]
    assert sets["barrier"] == [13, 14, 18]
    assert sets["vegetation"] == {"veg_a": [1], "veg_b": [1, 9]}
    assert sets["ember"] == {"trees": [1], "trees_heath": [1, 9]}
    # Groups inside any vegetation composite; built and barrier groups are not.
    assert sets["labels"] == {"wood": [1], "heath": [9]}
    assert sets["focal_extra"] == {}  # optional key, absent here
    assert sets["water"] == []        # optional key, absent here: no water bridging


def test_neighbourhood_class_sets_resolves_water_bridge_groups():
    sets = neighbourhood_class_sets({**NEIGHBOURHOOD, "water_bridge_groups": ["fresh", "salt"]}, CLASS_GROUPS,
                                    COMPOSITES)
    assert sets["water"] == [13, 14]  # salt 13 and fresh 14, sorted


def test_neighbourhood_class_sets_resolves_focal_extra_masks_from_groups_or_composites():
    sets = neighbourhood_class_sets({**NEIGHBOURHOOD, "focal_extra_masks": ["urban", "built"]}, CLASS_GROUPS,
                                    COMPOSITES)

    assert sets["focal_extra"] == {"urban": [20], "built": [20]}
    with pytest.raises(KeyError, match="town"):
        neighbourhood_class_sets({**NEIGHBOURHOOD, "focal_extra_masks": ["town"]}, CLASS_GROUPS, COMPOSITES)


def test_neighbourhood_class_sets_errors_on_unknown_names():
    with pytest.raises(KeyError, match="veg_z"):
        neighbourhood_class_sets({**NEIGHBOURHOOD, "vegetation_composites": ["veg_z"]}, CLASS_GROUPS, COMPOSITES)
    with pytest.raises(KeyError, match="lake"):
        neighbourhood_class_sets({**NEIGHBOURHOOD, "barrier_groups": ["lake"]}, CLASS_GROUPS, COMPOSITES)


# ---- zone sets -----------------------------------------------------------------


SETS = {
    "lsoa": {"source": "polygons", "path": "lsoa.shp", "id_field": "CODE", "id_name": "LSOA21CD"},
    "oa": {"source": "polygons", "path": "oa.shp", "id_field": "OA21CD"},
    "sq": {"source": "bng_squares", "size_m": 500},
}


def test_resolve_zone_sets_keeps_the_runs_order_and_fills_in_id_names():
    sets = resolve_zone_sets(SETS, ["sq", "oa", "lsoa"], "lsoa")
    assert list(sets) == ["sq", "oa", "lsoa"]
    assert sets["sq"]["id_name"] == "bng_ref"   # the default for squares
    assert sets["oa"]["id_name"] == "OA21CD"    # polygons default to their id_field
    assert sets["lsoa"]["id_name"] == "LSOA21CD"  # a given id_name is kept
    assert "id_name" not in SETS["oa"]          # the config section itself is not changed


def test_resolve_zone_sets_refuses_unknown_repeated_or_incomplete_sets():
    with pytest.raises(KeyError, match="Unknown zone sets"):
        resolve_zone_sets(SETS, ["lsoa", "msoa"], "lsoa")
    with pytest.raises(KeyError, match="twice"):
        resolve_zone_sets(SETS, ["lsoa", "lsoa"], "lsoa")
    with pytest.raises(ValueError, match="primary_zone_set"):
        resolve_zone_sets(SETS, ["sq"], "lsoa")
    with pytest.raises(KeyError, match="unknown source"):
        resolve_zone_sets({"h": {"source": "hexagons"}}, ["h"], "h")
    with pytest.raises(ValueError, match="needs path"):
        resolve_zone_sets({"p": {"source": "polygons", "id_field": "ID"}}, ["p"], "p")
    with pytest.raises(ValueError, match="needs size_m"):
        resolve_zone_sets({"s": {"source": "bng_squares"}}, ["s"], "s")
    with pytest.raises(ValueError, match="Zone set s: .*power of ten"):
        resolve_zone_sets({"s": {"source": "bng_squares", "size_m": 250}}, ["s"], "s")  # no grid reference


# ---- the project config --------------------------------------------------------


def test_the_project_config_default_run_has_the_settings_the_pipeline_needs():
    config = load_run_config(PROJECT_CONFIG)

    for key in ["run_name", "lcm_year", "lcm_path", "lcm_scheme", "zone_sets", "primary_zone_set",
                "derived_dir", "output_dir", "class_groups", "composite_groups", "neighbourhood"]:
        assert key in config


def test_the_project_config_zone_sets_resolve_for_every_run():
    for run in yaml.safe_load(PROJECT_CONFIG.read_text())["runs"]:
        sets = load_run_config(PROJECT_CONFIG, run)["zone_sets"]
        assert list(sets) == ["lsoa", "bng_1km", "bng_500m"]  # the order of the run's list
        assert sets["lsoa"]["id_name"] == "LSOA21CD"
        assert sets["bng_1km"]["id_name"] == "bng_ref"  # the default for squares


def test_the_project_config_class_groupings_are_valid():
    # Guards against config edits that leave a class unassigned or duplicated.
    groupings = yaml.safe_load(PROJECT_CONFIG.read_text())["class_groupings"]
    for grouping in groupings.values():
        validate_class_groups(grouping["class_groups"], LCM_CLASS_CODES["lcm2021_21class"])
        expand_composite_groups(grouping["composite_groups"], grouping["class_groups"])


def test_the_project_config_resolves_to_the_8_label_groups():
    sets = run_class_sets(load_run_config(PROJECT_CONFIG))

    vegetation = sets["vegetation"]
    assert list(vegetation) == ["veg_seminatural", "veg_no_arable", "veg_all"]
    # Nested: each composite adds one class (4 improved grassland, 3 arable),
    # so comparing the last two isolates the effect of arable.
    assert set(vegetation["veg_no_arable"]) - set(vegetation["veg_seminatural"]) == {4}
    assert set(vegetation["veg_all"]) - set(vegetation["veg_no_arable"]) == {3}
    assert set(vegetation["veg_seminatural"]) < set(vegetation["veg_no_arable"]) < set(vegetation["veg_all"])
    assert sets["barrier"] == [12, 13, 14, 15, 16, 17, 18]
    assert sets["focal_extra"] == {"urban": [20]}
    assert sets["built"] == [20, 21]
    assert len(sets["labels"]) == 8


def test_the_project_config_neighbourhood_settings_are_consistent():
    hood = load_run_config(PROJECT_CONFIG)["neighbourhood"]

    assert set(hood["island_min_settlement_ha"]) <= set(hood["min_settlement_ha"])
    assert hood["max_surface_distance_m"] >= max(hood["reach_distance_m"])
    assert isinstance(hood["nodata_barrier"], bool)
    assert isinstance(hood["block_barrier_corners"], bool)


def test_the_project_config_roads_settings_are_complete():
    roads = load_run_config(PROJECT_CONFIG)["neighbourhood"]["roads"]
    classes = {"Motorway", "A Road", "B Road", "Classified Unnumbered", "Unclassified", "Not Classified", "Unknown"}

    assert isinstance(roads["relabel_built"], bool) and isinstance(roads["barrier"], bool)
    for selection in (roads["relabel_selection"], roads["barrier_selection"]):
        assert set(selection) <= classes
        assert all(forms is None or isinstance(forms, list) for forms in selection.values())
    assert roads["footprint_half_width_m"] > 0 and roads["closing_radius_m"] > 0
    assert 0 < roads["ribbon_share"] <= 1


def test_the_project_config_intermix_defaults_are_among_the_swept_values():
    hood = load_run_config(PROJECT_CONFIG)["neighbourhood"]
    intermix = hood["intermix"]

    assert intermix["default"]["radius_m"] in hood["focal_radius_m"]
    assert intermix["default"]["share_min"] in intermix["share_min"]
    assert intermix["default"]["ratio_min"] in intermix["ratio_min"]
    assert intermix["ratio_min"] == sorted(intermix["ratio_min"])  # intermix_levels() needs this


def test_the_project_config_island_defaults_are_among_the_swept_values():
    hood = load_run_config(PROJECT_CONFIG)["neighbourhood"]
    island = hood["island"]

    assert island["default"]["enclosure_min"] in island["enclosure_min"]
    assert island["default"]["floor_min"] in island["floor_min"]
    assert island["default"]["max_ha"] in hood["max_island_ha"]
    assert all(0 <= value <= 1 for value in island["enclosure_min"] + island["floor_min"])


def test_the_project_config_isolated_settings_are_consistent():
    isolated = load_run_config(PROJECT_CONFIG)["neighbourhood"]["isolated"]

    assert isolated["default_distance_m"] in isolated["distance_m"]
    assert isolated["distance_m"] == sorted(isolated["distance_m"])
    assert isolated["default_town_min_ha"] in isolated["town_min_ha"]
    # settlement_isolation() needs every larger settlement to be at least this.
    assert isolated["max_settlement_ha"] <= min(isolated["town_min_ha"])
    assert isolated["max_settlement_ha"] <= isolated["nearby_settlement"]["min_ha"]


# ---- size_levels_ha ----------------------------------------------------------

SIZE_NEIGHBOURHOOD = {
    "classic_min_settlement_ha": [20, 50, 100],
    "isolated": {"max_settlement_ha": 20},
    "setting": {
        "size_cuts_ha": {"village": [5, 10, 20], "town": [50, 100, 200], "city": [1000, 2000, 5000]},
        "default_size_cuts_ha": {"village": 10, "town": 100, "city": 2000},
    },
}


def test_size_levels_are_the_sorted_union_of_classic_isolated_and_setting_sizes():
    # 20, 50 and 100 appear in more than one list but once in the union.
    assert size_levels_ha(SIZE_NEIGHBOURHOOD) == [5, 10, 20, 50, 100, 200, 1000, 2000, 5000]
    # An isolated maximum not in any other list is added (15 ha).
    other = {**SIZE_NEIGHBOURHOOD, "isolated": {"max_settlement_ha": 15}}
    assert size_levels_ha(other) == [5, 10, 15, 20, 50, 100, 200, 1000, 2000, 5000]


def test_size_levels_refuse_a_default_cut_that_is_not_swept():
    setting = {**SIZE_NEIGHBOURHOOD["setting"], "default_size_cuts_ha": {"village": 30, "town": 100, "city": 2000}}
    with pytest.raises(ValueError, match="village"):
        size_levels_ha({**SIZE_NEIGHBOURHOOD, "setting": setting})
