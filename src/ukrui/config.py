"""Project configuration (config/config.yml) and LCM class sets.

Port of read_run_config() (R/io.R), lcm_class_table() codes,
validate_class_groups() and expand_composite_groups() (R/lcm_classes.R) and
neighbourhood_class_sets() (R/neighbourhood.R). The YAML file stays the
single source of truth, read by both R and Python.
"""

from pathlib import Path

import yaml

# LCM class codes per class scheme. "lcm2021_21class" covers UKCEH LCM
# products from 2017 onwards (21 classes based on UKCEH Broad Habitats);
# earlier products (e.g. LCM2000) use other codes and need their own entry.
# Names are in R/lcm_classes.R, which the R analysis keeps using.
LCM_CLASS_CODES = {
    "lcm2021_21class": list(range(1, 22)),
}


def load_run_config(config_path: str | Path = "config/config.yml", run: str | None = None) -> dict:
    """Settings for one run: the run's own entries, the shared paths, its class
    grouping (class_groups and composite_groups) and the neighbourhood section.

    Args:
        config_path: the project config file.
        run: run name; None uses the config's default_run.

    Returns:
        dict with run_name, every key of the run's entry, derived_dir and
        output_dir, class_groups, composite_groups, neighbourhood and python
        (the Python pipeline's own settings, e.g. output_suffix).
    """
    config = yaml.safe_load(Path(config_path).read_text())
    run = run or config["default_run"]
    if run not in config["runs"]:
        raise KeyError(f"Run '{run}' not found in {config_path}. Available runs: {', '.join(config['runs'])}.")
    run_settings = config["runs"][run]

    grouping_name = run_settings["class_grouping"]
    if grouping_name not in config["class_groupings"]:
        raise KeyError(f"Class grouping '{grouping_name}' not found in {config_path}.")
    grouping = config["class_groupings"][grouping_name]

    return {
        "run_name": run,
        **run_settings,
        **config["paths"],
        "class_groups": grouping["class_groups"],
        "composite_groups": grouping["composite_groups"],
        "neighbourhood": config["neighbourhood"],
        "python": config.get("python", {}),
    }


def validate_class_groups(class_groups: dict[str, list[int]], class_codes: list[int]) -> dict[str, list[int]]:
    """Check that class_groups assigns every class code exactly once, so group
    fractions sum to 1 within each zone. Returns class_groups unchanged."""
    assigned = [code for codes in class_groups.values() for code in codes]
    unknown = sorted(set(assigned) - set(class_codes))
    duplicated = sorted({code for code in assigned if assigned.count(code) > 1})
    unassigned = sorted(set(class_codes) - set(assigned))
    if unknown:
        raise ValueError(f"Unknown class codes in groups: {unknown}")
    if duplicated:
        raise ValueError(f"Class codes in more than one group: {duplicated}")
    if unassigned:
        raise ValueError(f"Class codes not in any group: {unassigned}")
    return class_groups


def expand_composite_groups(
    composite_groups: dict[str, list[str]], class_groups: dict[str, list[int]]
) -> dict[str, list[int]]:
    """Resolve composites (lists of class group names) to sorted class codes.
    Composites may overlap."""
    expanded = {}
    for composite, group_names in composite_groups.items():
        unknown = [name for name in group_names if name not in class_groups]
        if unknown:
            raise KeyError(f"Unknown class groups in composite {composite}: {unknown}")
        expanded[composite] = sorted(code for name in group_names for code in class_groups[name])
    return expanded


def neighbourhood_class_sets(
    neighbourhood: dict, class_groups: dict[str, list[int]], composite_groups: dict[str, list[int]]
) -> dict:
    """Resolve the class sets named in the config's neighbourhood section into
    LCM class codes. Names, not codes, are used in the config so that sets
    follow any regrouping.

    Args:
        neighbourhood: the config's neighbourhood section.
        class_groups: group name -> class codes.
        composite_groups: composite name -> class codes (already expanded).

    Returns:
        dict with
            built       class codes of the built composite
            barrier     class codes of all barrier groups combined
            vegetation  composite name -> codes, one per vegetation composite
            ember       ember set name -> codes
            water       class codes of the water_bridge_groups (optional
                        key; [] if absent): water that settlements are
                        joined across (config water_bridge_m)
            focal_extra name -> codes for each class group or composite in
                        focal_extra_masks (optional key; e.g. urban), the
                        masks whose focal share is built besides the
                        vegetation composites. Composites are looked up
                        first, then class groups.
            labels      the class groups that lie inside the vegetation
                        composites (the patch labels; 8 groups in
                        provisional_v0), found by codes: class groups
                        partition the classes and composites are unions of
                        groups, so a group lies wholly inside or wholly out.
    """
    composite_names = [neighbourhood["built_composite"], *neighbourhood["vegetation_composites"]]
    unknown = [name for name in composite_names if name not in composite_groups]
    if unknown:
        raise KeyError(f"Unknown composites in neighbourhood config: {unknown}")

    focal_names = neighbourhood.get("focal_extra_masks", [])
    unknown = [name for name in focal_names if name not in composite_groups and name not in class_groups]
    if unknown:
        raise KeyError(f"Unknown focal_extra_masks in neighbourhood config: {unknown}")

    vegetation = {name: composite_groups[name] for name in neighbourhood["vegetation_composites"]}
    vegetation_codes = {code for codes in vegetation.values() for code in codes}
    return {
        "built": composite_groups[neighbourhood["built_composite"]],
        "barrier": expand_composite_groups({"barrier": neighbourhood["barrier_groups"]}, class_groups)["barrier"],
        "vegetation": vegetation,
        "ember": expand_composite_groups(neighbourhood["ember_sets"], class_groups),
        "focal_extra": {name: composite_groups.get(name, class_groups.get(name)) for name in focal_names},
        # Water that settlements may be joined across (optional key; empty
        # list when absent, so no water mask and no bridging).
        "water": expand_composite_groups(
            {"water": neighbourhood.get("water_bridge_groups", [])}, class_groups)["water"],
        "labels": {
            name: codes for name, codes in class_groups.items() if set(codes) <= vegetation_codes
        },
    }


def run_class_sets(run_config: dict) -> dict:
    """neighbourhood_class_sets() for a run config from load_run_config(),
    after checking its class groups against the run's LCM class scheme."""
    class_groups = validate_class_groups(run_config["class_groups"], LCM_CLASS_CODES[run_config["lcm_scheme"]])
    composites = expand_composite_groups(run_config["composite_groups"], class_groups)
    return neighbourhood_class_sets(run_config["neighbourhood"], class_groups, composites)


def size_levels_ha(neighbourhood: dict) -> list[float]:
    """Settlement size thresholds of the level table's size column, in ha,
    sorted: the classic minimum settlement sizes S, the isolated maximum
    settlement size, and every setting size cut (decided 2026-12-22). One
    column serves all three tests, which compare a settlement's size level
    with the position of their own value in this list; R computes the same
    list (R/rui_types.R size_levels_ha()).

    Raises:
        ValueError: if a default setting cut is not among its swept cuts.
    """
    setting = neighbourhood["setting"]
    for name, cut in setting["default_size_cuts_ha"].items():
        if cut not in setting["size_cuts_ha"][name]:
            raise ValueError(f"default_size_cuts_ha {name} = {cut} is not among size_cuts_ha {name}.")
    values = {
        *neighbourhood["classic_min_settlement_ha"],
        neighbourhood["isolated"]["max_settlement_ha"],
        *(cut for cuts in setting["size_cuts_ha"].values() for cut in cuts),
    }
    return sorted(float(v) for v in values)
