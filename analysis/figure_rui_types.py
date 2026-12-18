"""README figure: RUI types for north and east London and south Essex under
two vegetation composites.

Reads the exploratory four-type maps written by analysis/map_rui_types.py
(rui_types__<composite>__d100m__classic50ha.tif) and draws one panel per
composite, over north and east London and south Essex (BOUNDS).
Run from the project root:

    python analysis/figure_rui_types.py [--run london_se_rui_2022]

The 25 m maps are aggregated to 50 m blocks for display: each block shows
its most common non-zero code, so thin settlement edges are not lost to the
empty cells around them (a plain mode would drop them).

Colours (validated all-pairs for colour vision deficiency with the dataviz
skill's validate_palette.js, 2026-12-18): one hue per type, settlement at
full strength and vegetation as a light tint of the same hue.

Writes docs/images/rui_types_london_essex.png.
"""

import argparse
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from matplotlib.colors import ListedColormap, to_rgb
from matplotlib.patches import Patch
from rasterio.features import geometry_mask
from rasterio.windows import from_bounds
from shapely.geometry import box

from ukrui.config import load_run_config

COMPOSITES = {
    "veg_no_arable": "Vegetation without arable (veg_no_arable)",
    "veg_all": "All vegetation, incl. arable (veg_all)",
}
FRS_FILE = Path("data/Boundaries/FRS/FRA_DEC_2022_England_BFC.shp")
# North and east London and south Essex (BNG metres: xmin, ymin, xmax, ymax),
# matched by eye to a 1:400,000 QGIS view (2026-12-18). Land outside the
# fire and rescue service areas (sea, estuary) is left white.
BOUNDS = (512_000, 174_000, 607_000, 232_000)
BLOCK = 2  # 2 x 25 m = 50 m display cells
TYPES = {  # settlement code: (label, hue); vegetation code = code + 10
    1: ("Interface island", "#6a4ce2"),
    2: ("Isolated interface", "#00b894"),
    3: ("Intermix", "#f2a600"),
    4: ("Classic interface", "#ec4647"),
}
NOT_RUI_CODES = [5, 15]
TINT = 0.5  # share of white mixed into the hue for vegetation cells
LAND = "#f2f2f2"  # study area outside the RUI and its vegetation
OUTSIDE = "#ffffff"
# Vegetation of the panel's composite beyond reach of settlement. Shown so
# that the narrow fringes of most types are seen against the vegetation
# behind them (island patches are labelled whole, so without it islands
# look like most of the vegetation). Muted and darker than the tints: a
# light green is too close to the isolated tint (validate_palette.js).
BACKGROUND_VEGETATION = "#8fa07a"
BACKGROUND_CODE, OUTSIDE_CODE = 16, 17


def tint(hex_colour, share_white):
    """Mix a colour with white; share_white = 0 keeps the colour."""
    rgb = np.array(to_rgb(hex_colour))
    return tuple(rgb + (1 - rgb) * share_white)


def block_mode_nonzero(codes, block, n_codes):
    """Most common non-zero code in each block x block window (0 if none).

    Rows and columns that do not fill a whole block are dropped.
    """
    rows, cols = (codes.shape[0] // block) * block, (codes.shape[1] // block) * block
    windows = codes[:rows, :cols].reshape(rows // block, block, cols // block, block)
    counts = np.stack(
        [(windows == code).sum(axis=(1, 3)) for code in range(1, n_codes + 1)]
    )
    return np.where(counts.max(axis=0) > 0, counts.argmax(axis=0) + 1, 0)


def block_share(mask, block):
    """Share of cells equal to 1 in each block x block window."""
    rows, cols = (mask.shape[0] // block) * block, (mask.shape[1] // block) * block
    windows = mask[:rows, :cols].reshape(rows // block, block, cols // block, block)
    return (windows == 1).mean(axis=(1, 3))


def read_panel(path, vegetation_path, area, bounds):
    """Read the map over the bounds, aggregate it, add background
    vegetation where no RUI code applies, and mask outside the area."""
    with rasterio.open(path) as src:
        window = from_bounds(*bounds, transform=src.transform).round_offsets().round_lengths()
        codes = src.read(1, window=window)
        transform = src.window_transform(window)
    with rasterio.open(vegetation_path) as src:
        if src.transform != rasterio.open(path).transform:
            raise ValueError("vegetation mask and RUI map must share the grid")
        vegetation = src.read(1, window=window)
    # Not RUI (settlement 5, vegetation 15; decided 2026-12-18) is not shown:
    # its settlement is drawn as land and its vegetation as other vegetation.
    # The rasters keep the codes as a diagnostic of what the rules miss.
    codes = np.where(np.isin(codes, NOT_RUI_CODES), 0, codes)
    display = block_mode_nonzero(codes, BLOCK, n_codes=15)
    # Blocks with no RUI code that are mostly vegetation.
    is_background = (display == 0) & (block_share(vegetation, BLOCK) >= 0.5)
    display = np.where(is_background, BACKGROUND_CODE, display)
    display_transform = transform * transform.scale(BLOCK, BLOCK)
    outside = geometry_mask(
        area.geometry, out_shape=display.shape, transform=display_transform
    )
    extent = (
        display_transform.c,
        display_transform.c + display.shape[1] * display_transform.a,
        display_transform.f + display.shape[0] * display_transform.e,
        display_transform.f,
    )
    return display, outside, extent


def colour_map():
    """Colours for display codes 0-17: 0 land, 1-4 settlement, 11-14
    vegetation in reach, 16 other vegetation, 17 outside the study area
    (codes 5-10 and 15 do not occur)."""
    colours = [LAND] + [hue for _, hue in TYPES.values()]
    colours += [LAND] * 6  # codes 5-10
    colours += [tint(hue, TINT) for _, hue in TYPES.values()]
    colours += [LAND]  # code 15
    colours += [BACKGROUND_VEGETATION, OUTSIDE]
    return ListedColormap(colours)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default="london_se_rui_2022")
    args = parser.parse_args()
    cfg = load_run_config(run=args.run)
    exploration = Path(cfg["derived_dir"]) / args.run / "exploration"
    vegetation_dir = Path(cfg["derived_dir"]) / args.run / "neighbourhood" / "layers" / "masks_vegetation"

    frs = gpd.read_file(FRS_FILE)
    area = frs.clip(box(*BOUNDS))

    fig, axes = plt.subplots(2, 1, figsize=(8, 12), layout="constrained")
    for ax, (composite, title) in zip(axes, COMPOSITES.items()):
        path = exploration / f"rui_types__{composite}__d100m__classic50ha.tif"
        display, outside, extent = read_panel(path, vegetation_dir / f"{composite}.tif", area, BOUNDS)
        display = np.where(outside, OUTSIDE_CODE, display)
        ax.imshow(
            display, cmap=colour_map(), vmin=-0.5, vmax=OUTSIDE_CODE + 0.5,
            extent=extent, interpolation="nearest",
        )
        # Fire and rescue service boundaries, simplified: the full-resolution
        # coastline is so intricate in the estuary creeks that it draws as
        # solid blobs at this scale.
        area.simplify(100).boundary.plot(ax=ax, color="#999999", linewidth=0.5)
        # 10 km scale bar, bottom left.
        x0, y0 = BOUNDS[0] + 2_000, BOUNDS[1] + 2_000
        ax.plot([x0, x0 + 10_000], [y0, y0], color="#333333", linewidth=2)
        ax.text(x0 + 5_000, y0 + 800, "10 km", ha="center", va="bottom", fontsize=8, color="#333333",
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.8, "pad": 1})
        ax.set_xlim(BOUNDS[0], BOUNDS[2])
        ax.set_ylim(BOUNDS[1], BOUNDS[3])
        ax.set_title(title, loc="left", fontsize=11)
        ax.set_axis_off()

    # Legend fills column by column: settlement left, vegetation right.
    handles = [Patch(facecolor=hue, label=f"{label}: settlement") for label, hue in TYPES.values()]
    handles.append(Patch(visible=False, label=" "))  # spacer: columns of 5
    handles += [
        Patch(facecolor=tint(hue, TINT), label=f"{label}: vegetation")
        for label, hue in TYPES.values()
    ]
    handles.append(Patch(facecolor=BACKGROUND_VEGETATION, label="Other vegetation (panel's composite)"))
    fig.legend(
        handles=handles, loc="outside lower center", ncol=2, frameon=False, fontsize=8.5
    )
    fig.suptitle(
        "Provisional RUI types, north and east London and south Essex\n(LCM 2022, 25 m shown at 50 m)",
        fontsize=12,
    )

    out = Path("docs/images/rui_types_london_essex.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
