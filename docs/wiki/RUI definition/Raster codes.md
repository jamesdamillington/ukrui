---
id: 01M8VP0KN7G1MP3X4QRWRMEYCD
order: 1000
status: current
summary: How 1, 0, NA and Inf flow through masks, distances (R/neighbourhood.R) and patch layers (R/patches.R), with a worked example.
paths:
  - R/neighbourhood.R
  - R/patches.R
owner: james.millington@kcl.ac.uk
---
How the four cell values (1, 0, NA and Inf) move through the masks and distance layers in `R/neighbourhood.R`, and how the patch layers in `R/patches.R` differ (last section). The design and its reasons are on [RUI definition](../RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5") ("Neighbourhood stage"); this page shows how the code carries them out, because one step deliberately uses NA with the opposite meaning.

## What each value means

| Value | In masks | In distance layers |
| --- | --- | --- |
| 1 | Cell is in the set | — |
| 0 | Valid cell, not in the set | Cell is a target |
| NA | NoData | NoData only |
| Inf | — | Valid cell no target can reach, incl. barrier (water) cells |

Positive numbers in a distance layer are metres to the nearest target.

## How values flow

```mermaid
flowchart TD
  LCM["LCM class raster<br/>codes 1-21, NoData = NA"] --> CM["class_mask()"]
  CM --> M["Masks<br/>1 = in set, 0 = other valid, NA = NoData"]
  M --> SD["surface_distance()"]
  M --> ST["straight_distance()"]
  SD --> T["travel (internal, gridDist input)<br/>0 = target, 1 = passable incl. NoData,<br/>NA = barrier"]
  T --> GD["terra::gridDist()<br/>NA on barrier and unreachable cells"]
  ST --> TO["targets_only (internal)<br/>1 = target, NA = everything else"]
  TO --> DI["terra::distance()"]
  GD --> FD["finish_distance()<br/>NA/NaN to Inf, then NoData back to NA"]
  DI --> FD
  FD --> OUT["Distance layer<br/>metres; Inf = unreachable; NA = NoData only"]
```

The two internal rasters are where the codes change meaning:

- **`travel` in `surface_distance()`.** `terra::gridDist` reads NA as "cannot pass", so barrier cells are set to NA here, and NoData cells, NA in the masks, are first recoded to 1 so that they stay passable. NA in this raster means barrier, not NoData.
- **`targets_only` in `straight_distance()`.** `terra::distance` measures from NA cells to the nearest non-NA cell, so every non-target cell, NoData included, is NA here. Distances are therefore computed straight across NoData and water.
- **`finish_distance()`** puts the convention back for both: anything gridDist or distance left as NA or NaN (barrier, unreachable, or no target in the raster) becomes Inf, and NoData cells are then masked back to NA using the original mask.

`class_masks()`, `surface_distances()` and `straight_distances()` apply the same functions to each class set, one layer per set, so they follow the same coding.

## Worked example

One row of six 25 m cells, run through the mask and distance functions on 2026-12-02 (terra 1.9.50) and rerun with the same results on 2026-12-13 (terra 1.9-60). One row is enough here because masks and distances work on any grid; the patch functions do not (enclosure uses `terra::focal()`, which rejects one-row rasters), so their tests use grids of at least two rows and columns. Targets are the vegetation cell A; the barrier is the water cell C (the barrier mask also holds rock and sediment, 12 and 15-18).

| Cell | Land cover | Vegetation mask | Barrier mask |
| --- | --- | --- | --- |
| A | Improved grassland (4) | 1 | 0 |
| B | Urban (20) | 0 | 0 |
| C | Freshwater (14) | 0 | 1 |
| D | Urban (20) | 0 | 0 |
| E | NoData | NA | NA |
| F | Suburban (21) | 0 | 0 |

| Cell | `travel` | Surface (m) | Straight (m) |
| --- | --- | --- | --- |
| A | 0 | 0 | 0 |
| B | 1 | 25 | 25 |
| C | NA | Inf | 50 |
| D | 1 | Inf | 75 |
| E | 1 | NA | NA |
| F | 1 | Inf | 125 |

- C is water, so surface spread cannot enter it (Inf), but embers can cross it (50 m).
- D and F are valid cells that surface spread cannot reach in this one-row strip, because water blocks the only route, so they are Inf, not NA.
- E is NoData. It is passable inside `travel` (1), yet comes out NA in both layers, because NA in an output means NoData only. This will change once the 5 km buffered clip exists: NoData then becomes a barrier (NA in `travel`), while the outputs keep NA for NoData ([RUI definition](../RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"), decided 2026-12-02).

## Why Inf and not NA

The reach rule combines the two layers: `surface <= d | straight <= S`. With d = 100 m and S = 100 m, cell D gives `Inf <= 100 | 75 <= 100`, which is FALSE | TRUE = TRUE. Had D been NA, terra would give NA | TRUE = TRUE but NA | FALSE = NA, so results would depend on how each summary handled NA. With Inf, the rule is TRUE or FALSE on every valid cell and NA only on NoData. Leaving water out of a zone summary is a separate, explicit step using the barrier mask.

## Patch layers

Settlement masks follow the mask coding (1 / 0 / NA). The other patch layers describe patches, not cells, so they code differently:

| Layer | Patch cells | Other valid cells | NoData |
| --- | --- | --- | --- |
| Patch id | Integer id | NA | NA |
| Patch area | Hectares | NA | NA |
| Enclosure | Share 0-1, or NA | NA | NA |

[In patch id, area and enclosure layers, NA means "not a patch cell", so NA covers both other valid cells and NoData; the matching mask tells them apart.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-08 over="0 on valid cells outside patches, keeping NA for NoData only as in masks and distances"} An area or enclosure of 0 would read as a real value of a patch, and NA is what `terra::patches()` and `terra::zonal()` give off patches. Enclosure is also NA on a patch with no counted perimeter side (bordered only by barrier and NoData; see [RUI definition](../RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")). Patch ids are arbitrary and numbered separately in each composite, so the area, enclosure and label outputs all come from one id file and a patch is identified by composite and id together. In the id GeoTIFF, 0 is the NoData value, since ids start at 1.

[Patch area uses the nominal cell area (25 m x 25 m = 0.0625 ha).]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-08 over="terra's default cellSize, which reprojects planar cells to longitude/latitude and returns their area on the ellipsoid"} The ellipsoidal area differs slightly from 625 m2 and varies across British National Grid, which would make the minimum settlement size and large-patch thresholds depend on position.
