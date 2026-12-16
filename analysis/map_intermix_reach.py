"""How surface reach d changes the default intermix rule, for QGIS.

Exploratory. Run after snakemake and analysis/map_edge_ratio.py, from the
project root:

    python analysis/map_intermix_reach.py [--run london_se_rui_2022]

Applies the default intermix thresholds (config neighbourhood: intermix) at
every reach_distance_m. d acts twice: on which settlement cells are near
enough to vegetation, and on which vegetation cells are near settlement.
Islands are not yet taken out. Writes:
    <derived_dir>/<run>/exploration/intermix_pair__<composite>__d<reach>m.tif
        codes as in analysis/map_intermix.py
    <output_dir>/<run>/intermix_reach.csv        area in each code
    <output_dir>/<run>/intermix_reach_sites.csv  the same within 250 m of each
        reference fire (config reference_sites), and the code at its point
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from pyproj import Transformer

from map_intermix import COMPOSITES, SETTLEMENT, default_isolated, pair_map
from ukrui.config import load_run_config
from ukrui.focal import focal_window
from ukrui.intermix import intermix_levels
from ukrui.io import copy_style, read_bands, write_bands
from ukrui.outputs import git_commit, provenance_tags

CODES = ["neither", "other_settlement", "intermix_settlement", "intermix_vegetation", "other_vegetation",
         "isolated_settlement", "isolated_vegetation"]
SITE_RADIUS_M = 250  # stands in for the burned area, as in map_composites.R


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    sites = yaml.safe_load(Path("config/config.yml").read_text())["reference_sites"]
    nb = cfg["neighbourhood"]
    default = nb["intermix"]["default"]
    options = {"nodata_barrier": nb["nodata_barrier"], "block_corners": nb["block_barrier_corners"]}
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    layers, exploration = run_dir / "neighbourhood", run_dir / "exploration"
    tags = provenance_tags(cfg["run_name"], git_commit("."))

    def band(file, name):
        return read_bands(layers / f"{file}.vrt", [name])[0][name]

    bands, grid = read_bands(layers / "settlement_masks.vrt", [SETTLEMENT])
    settlement = bands[SETTLEMENT]
    isolated = default_isolated(layers, nb)
    barrier = band("masks_base", "barrier")
    cell = grid.transform.a
    cell_ha = cell**2 / 10_000
    window = focal_window(SITE_RADIUS_M, cell)
    half = window.shape[0] // 2
    to_grid = Transformer.from_crs(4326, grid.crs, always_xy=True)

    rows, site_rows = [], []
    for composite in COMPOSITES:
        name = f"{composite}__r{default['radius_m']:g}m"
        vegetation = band("masks_vegetation", composite)
        distance = band("surface_distance_vegetation", composite)
        share = band("focal_share", name)
        ratio = read_bands(exploration / f"edge_ratio__{SETTLEMENT}__{name}.tif")[0][name]
        for reach in nb["reach_distance_m"]:
            level = intermix_levels(
                settlement, distance, share, ratio, reach, default["share_min"], [default["ratio_min"]]
            )
            # Level 3 = the one ratio threshold is met.
            pair = pair_map(level, isolated, settlement, vegetation, barrier, 3, cell, reach, options)
            path = write_bands(
                exploration / f"intermix_pair__{composite}__d{reach:g}m.tif", {"intermix_pair": pair},
                grid, "uint8", 0, tags,
            )
            copy_style(Path(cfg["python"]["style_dir"]) / "intermix_pair.qml", path)

            def areas(cells):
                return dict(zip(CODES, (np.bincount(cells, minlength=7) * cell_ha).round(1)))

            key = {"composite": composite, "reach_m": reach}
            rows.append({**key, **areas(pair.ravel())})
            for site in sites.values():
                column, row = ~grid.transform * to_grid.transform(site["lon"], site["lat"])
                row, column = int(row), int(column)
                around = pair[row - half:row + half + 1, column - half:column + half + 1][window]
                site_rows.append({**key, "site": site["label"], "at_point": CODES[pair[row, column]], **areas(around)})

    out_dir = Path(cfg["output_dir"]) / cfg["run_name"]
    for table, file in [(rows, "intermix_reach.csv"), (site_rows, "intermix_reach_sites.csv")]:
        table = pd.DataFrame(table)
        table.to_csv(out_dir / file, index=False)
        print(f"{file}\n{table.drop(columns='neither').to_string(index=False)}\n")


if __name__ == "__main__":
    main()
