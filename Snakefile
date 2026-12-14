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
# Each rule runs its step in its own Python process (python -m ukrui.cli,
# decided 2026-12-14), so memory is freed after each job.
#
# Reruns: Snakemake reruns a rule when its input files, params or rule code
# change. Class codes and other settings are passed as params so a config
# edit reruns only the layers it affects. Edits inside the ukrui package are
# not detected: rerun the affected rules with --forcerun <rule>.
#
# Outputs carry config python.output_suffix ("_py" while compared with R),
# so they never overwrite R's files.

import sys
from pathlib import Path

from ukrui.config import load_run_config, run_class_sets
from ukrui.outputs import git_commit, output_file

CFG = load_run_config("config/config.yml", config.get("run"))
RUN = CFG["run_name"]
SUFFIX = CFG["python"].get("output_suffix", "")
SETS = run_class_sets(CFG)
RUN_DIR = Path(CFG["derived_dir"]) / RUN
NB_DIR = RUN_DIR / "neighbourhood"
COMMIT = git_commit(".")
# The Python running Snakemake (the ukrui environment), so steps run in it
# whether or not the environment is activated.
STEP = f"{sys.executable} -m ukrui.cli"
# Options every raster-writing step takes, for its provenance tags.
TAG_ARGS = f"--run {RUN} --commit {COMMIT}"

# Layers of each mask file, in R's band order: name -> class codes.
MASK_SETS = {
    "masks_base": {"built": SETS["built"], "barrier": SETS["barrier"]},
    "masks_vegetation": SETS["vegetation"],
    "masks_ember": SETS["ember"],
}


def out(folder, name, extension=".tif"):
    """Output path with the run's suffix, e.g. lcm_tiled_py.tif."""
    return str(output_file(folder, name, SUFFIX, extension))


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
    shell:
        "{STEP} study-area --boundaries {input:q} --buffer-m {params.buffer_m} --output {output:q}"


rule clip_lcm:
    input:
        lcm=CFG["lcm_path"],
        study_area=STUDY_AREA,
    output:
        LCM,
    params:
        style=RUN_DIR / "lcm_tiled.tif",
    shell:
        "{STEP} clip --lcm {input.lcm:q} --study-area {input.study_area:q} "
        "--style-reference {params.style:q} --output {output:q} {TAG_ARGS}"


rule select_zones:
    input:
        zones=CFG["zones_path"],
        study_area=STUDY_AREA,
    output:
        ZONES,
    params:
        id_field=CFG["zone_id_field"],
        id_name=CFG["zone_id_name"],
    shell:
        "{STEP} zones --zones {input.zones:q} --id-field {params.id_field} --id-name {params.id_name} "
        "--study-area {input.study_area:q} --output {output:q}"


rule mask:
    input:
        LCM,
    output:
        MASK_LAYER,
    params:
        class_codes=lambda wc: MASK_SETS[wc.group][wc.layer],
    shell:
        "{STEP} mask --lcm {input:q} --codes {params.class_codes} --layer {wildcards.layer} "
        "--output {output:q} {TAG_ARGS}"


rule stack_masks:
    input:
        lambda wc: [MASK_LAYER.format(group=wc.group, layer=layer) for layer in MASK_SETS[wc.group]],
    output:
        MASK_STACK,
    params:
        layers=lambda wc, input: " ".join(f"{name}={path}" for name, path in zip(MASK_SETS[wc.group], input)),
        style=lambda wc: NB_DIR / f"{wc.group}.tif",
    shell:
        "{STEP} stack --layers {params.layers} --style-reference {params.style:q} --output {output:q} {TAG_ARGS}"
