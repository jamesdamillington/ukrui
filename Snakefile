# Python raster pipeline (decided 2026-12-14; replaces the raster part of
# _targets.R once its outputs match R's). Run from the project root in the
# ukrui conda environment:
#
#   snakemake -n                                  # dry run: what would run
#   snakemake --cores 4                           # the config's default run
#   snakemake --cores 4 --config run=england_rui_2022
#
# One rule per layer, so independent layers run in parallel (--cores). Each
# layer is a single-band GeoTIFF under neighbourhood/layers/<file>/; a VRT
# with R's file name stacks them with R's band names and style.
#
# Reruns: Snakemake reruns a rule when its input files, params or rule code
# change. Class codes and other settings are passed as params so a config
# edit reruns only the layers it affects. Edits inside the ukrui package are
# not detected: rerun the affected rules with --forcerun <rule>.
#
# Outputs carry config python.output_suffix ("_py" while compared with R),
# so they never overwrite R's files.

from pathlib import Path

from ukrui import pipeline as steps
from ukrui.config import load_run_config, run_class_sets
from ukrui.outputs import git_commit, output_file, provenance_tags

CFG = load_run_config("config/config.yml", config.get("run"))
RUN = CFG["run_name"]
SUFFIX = CFG["python"].get("output_suffix", "")
SETS = run_class_sets(CFG)
RUN_DIR = Path(CFG["derived_dir"]) / RUN
NB_DIR = RUN_DIR / "neighbourhood"
COMMIT = git_commit(".")

# Layers of each mask file, in R's band order: name -> class codes.
MASK_SETS = {
    "masks_base": {"built": SETS["built"], "barrier": SETS["barrier"]},
    "masks_vegetation": SETS["vegetation"],
    "masks_ember": SETS["ember"],
}


def out(folder, name, extension=".tif"):
    """Output path with the run's suffix, e.g. lcm_tiled_py.tif."""
    return str(output_file(folder, name, SUFFIX, extension))


def tags():
    """Provenance tags, timed when each file is written."""
    return provenance_tags(RUN, COMMIT)


LCM = out(RUN_DIR, "lcm_tiled")
STUDY_AREA = out(RUN_DIR, "study_area", ".gpkg")
ZONES = out(RUN_DIR, "zones", ".gpkg")
MASK_LAYER = out(NB_DIR / "layers" / "{group}", "{layer}")
MASK_STACK = out(NB_DIR, "{group}", ".vrt")

wildcard_constraints:
    group="|".join(MASK_SETS),


rule all:
    input:
        LCM,
        ZONES,
        expand(MASK_STACK, group=MASK_SETS),


rule study_area:
    input:
        CFG["study_area_path"],
    output:
        STUDY_AREA,
    params:
        buffer_m=CFG["study_area_buffer_m"],
    run:
        steps.study_area_step(input[0], params.buffer_m, output[0])


rule clip_lcm:
    input:
        lcm=CFG["lcm_path"],
        study_area=STUDY_AREA,
    output:
        LCM,
    run:
        steps.clip_step(input.lcm, input.study_area, output[0], tags(),
                        style_reference=RUN_DIR / "lcm_tiled.tif")


rule select_zones:
    input:
        zones=CFG["zones_path"],
        study_area=STUDY_AREA,
    output:
        ZONES,
    params:
        id_field=CFG["zone_id_field"],
        id_name=CFG["zone_id_name"],
    run:
        steps.zones_step(input.zones, params.id_field, params.id_name, input.study_area, output[0])


rule mask:
    input:
        LCM,
    output:
        MASK_LAYER,
    params:
        class_codes=lambda wc: MASK_SETS[wc.group][wc.layer],
    run:
        steps.mask_step(input[0], params.class_codes, wildcards.layer, output[0], tags())


rule stack_masks:
    input:
        lambda wc: [MASK_LAYER.format(group=wc.group, layer=layer) for layer in MASK_SETS[wc.group]],
    output:
        MASK_STACK,
    run:
        layers = dict(zip(MASK_SETS[wildcards.group], input))
        steps.stack_step(layers, output[0], NB_DIR / f"{wildcards.group}.tif", tags())
