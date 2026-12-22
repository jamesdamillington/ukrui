---
id: 01M8VP0KN7G1MP3X4QRWRMEYCD
order: 1000
status: current
summary: How 1, 0, NoData and Inf flow through masks, distances and patch layers (src/ukrui), with a worked example.
paths:
  - src/ukrui/masks.py
  - src/ukrui/distances.py
  - src/ukrui/patches.py
  - src/ukrui/settlements.py
  - src/ukrui/islands.py
owner: james.millington@kcl.ac.uk
---
How the cell values move through the masks and distance layers (`src/ukrui/masks.py`, `src/ukrui/distances.py`), and how the patch layers (`src/ukrui/patches.py`; settlement masks in `settlements.py` and enclosure in `islands.py` since 2026-12-22) differ (last section). The design and its reasons are on [RUI definition](../RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5") ("Neighbourhood stage"). The codes are those the R pipeline used, kept when the raster stage moved to Python on 2026-12-14, so files read the same in QGIS and R (as NA, Inf and numbers) whichever produced them. Terms are defined in the [Glossary](../Overview/Glossary.md "id=01MABVS8VKAV81ZRJAXC51DGZR").

## What each value means

| Value | In masks | In distance layers |
| --- | --- | --- |
| 1 | Cell is in the set | — |
| 0 | Valid cell, not in the set | Cell is a target |
| NoData | NoData (stored as 255) | NoData only (stored as NaN) |
| Inf | — | Valid cell no target reaches, incl. barrier cells and cells beyond the surface-distance cap |

Positive numbers in a distance layer are metres to the nearest target. Masks are 1-byte files with 255 as their NoData value, so QGIS and terra read those cells as NoData (NA in R). Distance files are float32 with no NoData value: NaN is NoData and Inf is stored as Inf.

## How values flow

```mermaid
flowchart TD
  LCM["LCM class band<br/>codes 1-21, NoData = 0"] --> CM["class_mask()"]
  CM --> M["Masks<br/>1 = in set, 0 = other valid, 255 = NoData"]
  M --> SD["surface_distance()<br/>paths around barrier and NoData cells,<br/>capped at max_surface_distance_m"]
  M --> ST["straight_distance()<br/>exact Euclidean, ignores barriers and NoData"]
  SD --> OUT["Distance layer<br/>metres; Inf = not reached; NaN = NoData only"]
  ST --> OUT
```

- **`surface_distance()`** searches outwards from every target cell at once (a multi-source shortest-path search), stepping 25 m along rows and columns and 25 m x √2 diagonally, as `terra::gridDist` did. It never enters a barrier cell, nor a NoData cell when config `nodata_barrier` is true (the default since 2026-12-15; R's `gridDist` passed through NoData). Since 2026-12-15 it also refuses a diagonal step between two barrier cells that touch only at a corner (config `block_barrier_corners`), so a barrier line one cell wide seals; `gridDist` allowed such steps. On London SE this changed 0.005-0.13% of valid cells per surface-distance layer, all to longer distances, and moved 261-743 cells per layer across the 100 m reach threshold. Cells it does not reach within the cap (2,500 m, config `max_surface_distance_m`), barrier cells and cells cut off by barriers are Inf; NoData cells are then set to NaN.
- **`straight_distance()`** is the exact Euclidean distance transform (`scipy.ndimage.distance_transform_edt`), measured straight across NoData and barriers; NoData cells are then set to NaN. If a mask has no target cell, every valid cell is Inf.

## Worked example

One row of six 25 m cells, run through the mask and distance functions (first with R on 2026-12-02 and 2026-12-13; the Python functions gave the same values on 2026-12-14). Targets are the vegetation cell A; the barrier is the water cell C (the barrier mask also holds rock and sediment, 12 and 15-18).

| Cell | Land cover | Vegetation mask | Barrier mask |
| --- | --- | --- | --- |
| A | Improved grassland (4) | 1 | 0 |
| B | Urban (20) | 0 | 0 |
| C | Freshwater (14) | 0 | 1 |
| D | Urban (20) | 0 | 0 |
| E | NoData | NoData | NoData |
| F | Suburban (21) | 0 | 0 |

| Cell | Surface (m) | Straight (m) |
| --- | --- | --- |
| A | 0 | 0 |
| B | 25 | 25 |
| C | Inf | 50 |
| D | Inf | 75 |
| E | NoData | NoData |
| F | Inf | 125 |

- C is water, so surface spread cannot enter it (Inf), but embers can cross it (50 m).
- D and F are valid cells that surface spread cannot reach in this one-row strip, because water blocks the only route, so they are Inf, not NoData.
- E is NoData, and comes out NoData in both layers, because NoData in an output means NoData only. Since 2026-12-15 surface spread may not pass through it (config `nodata_barrier`); straight-line distance still measures across it. Before that, NoData was passable ([RUI definition](../RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"), decided 2026-12-02).

## Why Inf and not NoData

The reach rule combines the two layers: `surface <= d | straight <= S`. With d = 100 m and S = 100 m, cell D gives `Inf <= 100 | 75 <= 100`, which is FALSE | TRUE = TRUE. Had D been NA, R would give NA | TRUE = TRUE but NA | FALSE = NA, so results would depend on how each summary handled NA. With Inf, the rule is TRUE or FALSE on every valid cell and NA only on NoData. Leaving water out of a zone summary is a separate, explicit step using the barrier mask. Cells beyond the 2,500 m cap are Inf as well, which leaves every reach rule unchanged, since d and S are far below the cap.

## Patch layers

Settlement masks follow the mask coding (1 / 0 / 255). The other patch layers describe patches, not cells, so they code differently:

| Layer | Patch cells | Other valid cells | NoData |
| --- | --- | --- | --- |
| Patch id (uint32) | Integer id from 1 | 0 (the file's NoData value) | 0 |
| Patch area (float32) | Hectares | NaN | NaN |
| Enclosure (float32) | Share 0-1, or NaN | NaN | NaN |

The enclosure raster shows each patch on its own, with road sides onto other vegetation counted as open land; interface islands also take groups of patches across roads into account, so they come from the island tables, not from this raster (2026-12-18).

[In patch id, area and enclosure layers, NA means "not a patch cell", so NA covers both other valid cells and NoData; the matching mask tells them apart.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-08 over="0 on valid cells outside patches, keeping NA for NoData only as in masks and distances"} An area or enclosure of 0 would read as a real value of a patch. In the files, ids use 0 as their NoData value and area and enclosure use NaN, so QGIS and R read all three as NA off patches. Enclosure is also NaN on a patch with no counted perimeter side (bordered only by barrier and NoData; see [RUI definition](../RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")). Patch ids are arbitrary (the order `scipy.ndimage.label` meets patches) and numbered separately in each composite, so the area, enclosure and label outputs all come from one id file and a patch is identified by composite and id together.

[Patch area uses the nominal cell area (25 m x 25 m = 0.0625 ha).]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-08 over="terra's default cellSize, which reprojects planar cells to longitude/latitude and returns their area on the ellipsoid"} The ellipsoidal area differs slightly from 625 m2 and varies across British National Grid, which would make the minimum settlement size and large-patch thresholds depend on position.

## Nearest settlement and level table codes

Two later outputs (2026-12-21) code cells in their own ways:

| Output | Value | Meaning |
| --- | --- | --- |
| `nearest_settlement` (int32) | 0 or more | Flat index (row x width + column) of the nearest settlement cell by surface distance |
| `nearest_settlement` | -1 (the file's NoData) | No settlement cell within the largest d, or NoData |
| Level table, settlement columns | 0 to the number of swept values | Swept values passed (see the Glossary's level) |
| Level table, `town_<T>ha` | 254 | Settlement too large to be isolated |
| Level table, settlement columns of vegetation rows | 255 | No settlement cell within the largest d |
| Level table, `veg_reach`, `in_island_<k>` | NA | Settlement rows: these columns describe vegetation cells only |

`surface_distance_island` follows the distance coding above (metres, Inf beyond the largest d or behind barriers, NaN on NoData).
