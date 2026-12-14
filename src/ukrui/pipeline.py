"""Pipeline steps: one function per Snakemake rule (Snakefile at the root).

Each step reads its input files, calls the analytical functions and writes
one output, tagged with its provenance. Like ukrui.io, these functions touch
files; the analysis itself stays in the other modules, so a step is only
reading, one call and writing. Steps take plain values (paths, class codes,
metres), not the config, so Snakemake can see exactly which settings each
output depends on and rerun only what a config change affects.
"""

from pathlib import Path

import geopandas as gpd

from ukrui import MASK_NODATA
from ukrui.clip import LCM_BAND_NAMES, buffer_study_area, clip_raster, select_zones, study_area
from ukrui.io import copy_style, read_bands, read_zones, write_bands, write_stack_vrt, write_vector_layers
from ukrui.masks import LCM_NODATA, class_mask

# Layer names in the study-area GeoPackage.
STUDY_AREA_LAYER = "study_area"
BUFFERED_LAYER = "buffered"


def study_area_step(boundaries_path: str | Path, buffer_m: float, output: str | Path) -> Path:
    """Dissolve the study-area boundaries and buffer them, both kept as
    layers of one GeoPackage: the buffer bounds the clip, the unbuffered
    area selects the zones."""
    area = study_area(gpd.read_file(boundaries_path))
    return write_vector_layers(output, {STUDY_AREA_LAYER: area, BUFFERED_LAYER: buffer_study_area(area, buffer_m)})


def clip_step(
    lcm_path: str | Path, study_area_path: str | Path, output: str | Path, tags: dict,
    style_reference: str | Path | None = None,
) -> Path:
    """Clip the source LCM (bands class, probability, purity) to the
    buffered study area, with the style of style_reference (R's clip) if
    given and styled."""
    buffered = gpd.read_file(study_area_path, layer=BUFFERED_LAYER)
    bands, grid = clip_raster(lcm_path, buffered, band_names=LCM_BAND_NAMES)
    path = write_bands(output, bands, grid, "uint8", LCM_NODATA, tags=tags)
    if style_reference is not None:
        copy_style(style_reference, path)
    return path


def zones_step(
    zones_path: str | Path, id_field: str, id_name: str, study_area_path: str | Path, output: str | Path
) -> Path:
    """Select the zones whose point on surface lies in the unbuffered study
    area, with the id renamed (e.g. CODE -> LSOA21CD)."""
    area = gpd.read_file(study_area_path, layer=STUDY_AREA_LAYER)
    zones = select_zones(read_zones(zones_path, id_field, id_name), area)
    return write_vector_layers(output, {"zones": zones})


def mask_step(lcm_path: str | Path, class_codes: list[int], layer: str, output: str | Path, tags: dict) -> Path:
    """One class mask (1 in the class set, 0 other valid cells, 255
    NoData) as a single-band file whose band is named layer."""
    bands, grid = read_bands(lcm_path, ["class"])
    return write_bands(output, {layer: class_mask(bands["class"], class_codes)}, grid, "uint8", MASK_NODATA, tags=tags)


def stack_step(layers: dict[str, str | Path], output: str | Path, style_reference: str | Path, tags: dict) -> Path:
    """Stack single-layer files into a VRT under R's file name, and give it
    the style of R's file (style_reference, e.g. masks_vegetation.tif) if
    there is one."""
    path = write_stack_vrt(output, layers, tags=tags)
    copy_style(style_reference, path)
    return path
