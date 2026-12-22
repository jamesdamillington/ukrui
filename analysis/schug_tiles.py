"""Extract the Schug et al. (2023) WUI tiles that cover a run's study area.

Source: the global WUI map, Zenodo record 7941460, file EU.zip (1.9 GB;
download it by hand into data/Schug_WUI/). The map is cut into 100 km tiles
of 10 m cells (Byte, NoData 255) on the FORCE grid in the EQUI7 Europe
projection (azimuthal equidistant). The tile numbering is not documented in
the record or the GitHub repository; the zip's EU/datacube-definition.prj
gives it:
    line 1     CRS (WKT)
    lines 2-3  grid origin, geographic
    lines 4-5  grid origin, projected (x0, y0)
    line 6     tile size (m)
    line 7     block size (m)
A tile X####_Y#### spans x0 + X * size to x0 + (X + 1) * size, and from
y0 - Y * size down to y0 - (Y + 1) * size (rows count down from the top).

Tiles are chosen from the bounding box of the run's study area plus its clip
buffer, read from the boundary file's header (no geometries): at 100 km
tiles a box is enough, though it brings in some edge tiles with no study-area
land (for England: parts of Wales and southern Scotland). All-sea tiles are
not in the zip and are skipped.

Usage (ukrui env, from the project root):
    python analysis/schug_tiles.py [--run england_rui_2022]

Reads data/Schug_WUI/EU.zip; writes, under data/Schug_WUI/:
    EU/X####_Y####/WUI.tif (+ .aux.xml)   the selected tiles, as in the zip
    <run>_tiles.csv                       tile names and extents (EQUI7 m)

Memory: zipfile streams each member to disk; peak use is a few hundred MB
(imports), whatever the zip size.
"""

import argparse
import math
import zipfile
from pathlib import Path

# ukrui first: importing it sets PROJ_DATA, which pyogrio's GDAL needs when
# the conda env is not activated.
from ukrui.config import load_run_config

import pandas as pd
import pyogrio
from pyproj import Transformer

GRID_MEMBER = "EU/datacube-definition.prj"


def read_grid(zf: zipfile.ZipFile) -> dict:
    """CRS, projected origin and tile size from the FORCE grid definition."""
    lines = zf.read(GRID_MEMBER).decode().splitlines()
    return {
        "crs": lines[0],
        "x0": float(lines[3]),
        "y0": float(lines[4]),
        "size": float(lines[5]),
    }


def buffered_bounds(study_area_path: Path, buffer_m: float, to_crs: str) -> tuple:
    """Study-area bounding box plus buffer_m, reprojected to to_crs.

    Reads only the file's header extent. The buffer is added in the file's
    own metric CRS (a true distance); densified edges make the reprojected
    box contain the curved image of the original one.
    """
    info = pyogrio.read_info(study_area_path)
    xmin, ymin, xmax, ymax = info["total_bounds"]
    to_grid = Transformer.from_crs(info["crs"], to_crs, always_xy=True)
    return to_grid.transform_bounds(
        xmin - buffer_m, ymin - buffer_m, xmax + buffer_m, ymax + buffer_m,
        densify_pts=21,
    )


def tiles_for_bounds(grid: dict, bounds: tuple) -> pd.DataFrame:
    """Every grid tile (name and extent) overlapping a box in the grid CRS."""
    xmin, ymin, xmax, ymax = bounds
    x0, y0, size = grid["x0"], grid["y0"], grid["size"]
    cols = range(math.floor((xmin - x0) / size), math.floor((xmax - x0) / size) + 1)
    rows = range(math.floor((y0 - ymax) / size), math.floor((y0 - ymin) / size) + 1)
    return pd.DataFrame(
        [
            {
                "tile": f"X{col:04d}_Y{row:04d}",
                "xmin": x0 + col * size,
                "ymin": y0 - (row + 1) * size,
                "xmax": x0 + (col + 1) * size,
                "ymax": y0 - row * size,
            }
            for col in cols
            for row in rows
        ]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--zip", default="data/Schug_WUI/EU.zip", type=Path)
    parser.add_argument("--run", default="england_rui_2022",
                        help="config run whose study area and buffer to use")
    args = parser.parse_args()
    out_dir = args.zip.parent

    run_config = load_run_config(run=args.run)
    with zipfile.ZipFile(args.zip) as zf:
        grid = read_grid(zf)
        bounds = buffered_bounds(
            Path(run_config["study_area_path"]),
            run_config["study_area_buffer_m"],
            grid["crs"],
        )
        tiles = tiles_for_bounds(grid, bounds)
        members = set(zf.namelist())
        # All-sea tiles were never written, so are absent from the zip.
        selected = tiles.loc[[f"EU/{t}/WUI.tif" in members for t in tiles["tile"]]]

        for tile in selected["tile"]:
            for name in (f"EU/{tile}/WUI.tif", f"EU/{tile}/WUI.tif.aux.xml"):
                if name in members:
                    zf.extract(name, out_dir)  # streamed to disk in chunks

    out_csv = out_dir / f"{args.run}_tiles.csv"
    selected.to_csv(out_csv, index=False)
    print(f"{len(selected)} of {len(tiles)} tiles in the box are in the zip; "
          f"extracted to {out_dir / 'EU'}; wrote {out_csv}")


if __name__ == "__main__":
    main()
