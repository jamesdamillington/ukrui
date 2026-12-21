"""Check the nearest-settlement layer against the per-type path searches of
intermix.label_vegetation(), on a four-type map from map_rui_types.py.

A vegetation cell within reach d takes the RUI type of the nearest
settlement cell (decided 2026-12-16). map_rui_types.py finds it with one
surface distance per type; the nearest_settlement layer (2026-12-21)
records the nearest settlement cell once, so the type can be looked up for
any definition. The two should differ only where a vegetation cell is
equally far from settlement cells of different types: label_vegetation()
gives the type first in type order, the lookup whichever cell the path
search reached first (accepted 2026-12-21).

Vegetation in island patches is island whatever its nearest settlement, so
cells coded island vegetation on the map are left out unless the lookup
also says island.

Usage, from the project root (ukrui env), after map_rui_types.py and the
nearest_settlement rule:
    python analysis/compare_vegetation_labels.py [--run RUN] [--map NAME] [--write]

--write saves the differing cells for QGIS as
<run>/exploration/vegetation_ties__<map>.tif: code = map type x 10 + lookup
type (types 1 island ... 5 not RUI), e.g. 34 = intermix on the map, classic
by lookup; 0 elsewhere. A style with the common codes is written beside it.
"""

import argparse
from pathlib import Path

import numpy as np

from ukrui.config import load_run_config
from ukrui.io import read_bands, write_bands

SETTLEMENT = "settlement_0.4ha"
TYPES = ["island", "isolated", "intermix", "classic", "not RUI"]
VEGETATION_OFFSET = 10  # map codes: settlement 1-5, vegetation 11-15


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", help="config run (default: the config's default_run)")
    parser.add_argument("--map", default="rui_types__veg_all__d100m__classic50ha",
                        help="four-type map in <run>/exploration/, without .tif")
    parser.add_argument("--reach-m", type=float, default=100, help="the map's reach d")
    parser.add_argument("--composite", default="veg_all", help="the map's vegetation composite")
    parser.add_argument("--write", action="store_true", help="write the differing cells as a raster for QGIS")
    args = parser.parse_args()

    cfg = load_run_config("config/config.yml", args.run)
    run_dir = Path(cfg["derived_dir"]) / cfg["run_name"]
    layers = run_dir / "neighbourhood"

    bands, grid = read_bands(run_dir / "exploration" / f"{args.map}.tif")
    codes = next(iter(bands.values()))
    nearest = read_bands(layers / "nearest_settlement.vrt", [SETTLEMENT])[0][SETTLEMENT]
    distance = read_bands(layers / "surface_distance_settlement.vrt", [SETTLEMENT])[0][SETTLEMENT]

    is_vegetation_coded = codes > VEGETATION_OFFSET
    settlement_codes = np.where(codes <= len(TYPES), codes, 0).ravel()
    # Lookup: the nearest settlement cell's type, for cells within d of it.
    vegetation = read_bands(layers / "masks_vegetation.vrt", [args.composite])[0][args.composite] == 1
    in_reach = vegetation & (nearest >= 0) & (distance <= args.reach_m)
    looked_up = np.where(in_reach, settlement_codes[np.where(nearest >= 0, nearest, 0)], 0)

    from_map = np.where(is_vegetation_coded, codes - VEGETATION_OFFSET, 0)
    candidates = (from_map > 0) | ((looked_up > 0) & (codes == 0))
    island_patch = (from_map == 1) & (looked_up != 1)  # island vegetation by patch, not by nearest
    compared = candidates & ~island_patch
    differ = compared & (from_map != looked_up)

    cell_ha = (cfg.get("cell_size_m", 25) ** 2) / 10_000
    print(f"Map {args.map}, d = {args.reach_m:g} m")
    print(f"vegetation cells compared: {compared.sum():,} ({compared.sum() * cell_ha:,.0f} ha); "
          f"island-patch cells left out: {island_patch.sum():,}")
    print(f"differ: {differ.sum():,} ({100 * differ.sum() / max(compared.sum(), 1):.3f}%)")
    pairs, counts = np.unique(np.stack([from_map[differ], looked_up[differ]]), axis=1, return_counts=True)
    for (old, new), n in zip(pairs.T, counts):
        old_name = TYPES[old - 1] if old else "none"
        new_name = TYPES[new - 1] if new else "none"
        print(f"  map {old_name:9s} -> lookup {new_name:9s} {n:,}")

    if args.write:
        difference = np.where(differ, from_map * 10 + looked_up, 0).astype(np.uint8)
        path = write_bands(run_dir / "exploration" / f"vegetation_ties__{args.map}.tif",
                           {"map_x10_plus_lookup": difference}, grid, "uint8", 0)
        path.with_suffix(".qml").write_text(_style(pairs.T))
        print(f"Wrote {path}")


def _style(pairs) -> str:
    """A paletted QGIS style for the code pairs found (map x 10 + lookup)."""
    colours = ["#e41a1c", "#377eb8", "#4daf4a", "#984ea3", "#ff7f00", "#a65628", "#f781bf", "#999999"]
    entries = "\n".join(
        f'        <paletteEntry value="{old * 10 + new}" color="{colours[i % len(colours)]}" alpha="255" '
        f'label="map {TYPES[old - 1] if old else 'none'}, lookup {TYPES[new - 1] if new else 'none'}"/>'
        for i, (old, new) in enumerate(pairs))
    return ("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n<qgis version=\"3.40\">\n  <pipe>\n"
            '    <rasterrenderer type="paletted" opacity="1" alphaBand="-1" band="1">\n      <colorPalette>\n'
            f"{entries}\n      </colorPalette>\n    </rasterrenderer>\n  </pipe>\n</qgis>\n")


if __name__ == "__main__":
    main()
