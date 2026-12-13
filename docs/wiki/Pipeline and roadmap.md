---
id: 01M9RC9KBDM0KX73J8DS3ZXZ51
order: 4500
status: current
owner: james.millington@kcl.ac.uk
summary: The layers the pipeline builds, what each depends on, how long each takes, what a change reruns, and the steps still to come before England.
paths:
  - _targets.R
  - config/config.yml
---
This page covers the layers the pipeline (`_targets.R`) builds and what each one depends on. It gives how long each layer takes and which changes force a rebuild. It also sets out what remains between today and a full England run with validation. Why each layer exists is on [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"), and how cells are coded is on [Raster codes](RUI%20definition/Raster%20codes.md "id=01M8VP0KN7G1MP3X4QRWRMEYCD").

## Compute once, sweep cheaply

The pipeline splits work in two:

- **Slow, computed once per run.** These are the per-cell layers that need a whole-raster pass, such as distances, patches and enclosure. They are written to `data/derived/<run>/` and reused by every later step.
- **Cheap, applied many times.** These are the candidate thresholds: reach distance d, enclosure threshold, large-patch size and maximum island size. They are not in the pipeline yet, because they apply at the classification step. Testing hundreds of definitions then compares stored layers with numbers and recomputes no layer.

Minimum settlement size is the exception. Each candidate (1, 5 and 25 ha) gets its own settlement layer, because a later layer (enclosure) is built from it.

Nothing is rebuilt on every run. `targets` reruns a step only when its code, its inputs or its slice of the config changes. After any config edit, `tar_outdated()` lists every step, because it cannot yet tell which slice changed. `tar_make()` then rebuilds only the steps whose inputs did change. A dozen small config steps do re-evaluate after every config edit, but each takes under a second.

## Order of creation

The figures are from the first Phase 1 run (london_se_rui_2022) on 2026-12-13, on the local workstation. Each step ran on one thread. The run covered 31.0M valid cells and 9,701 LSOAs, and took 12.5 minutes in all. Red boxes take over a minute. Dashed boxes are not built yet.

```mermaid
flowchart TD
  LCMGB["GB LCM 2022<br/>25 m, 3 bands"] --> LCM
  FRS["FRS boundaries"] --> SA["study area"]
  SA --> SAB["study area + 5 km<br/>56 s"]
  SAB --> LCM["lcm_tiled<br/>8 s"]
  LSOA["LSOA 2021 BFC"] --> Z["zones<br/>25 s"]
  SA --> Z
  LCM --> CF["class fractions, confidence<br/>25 s"]
  Z --> CF
  CF --> ZC["zone_composition.csv<br/>under 1 s"]
  LCM --> MB["masks_base<br/>9 s"]
  LCM --> MV["masks_vegetation<br/>16 s"]
  LCM --> ME["masks_ember<br/>21 s"]
  MV --> SD["surface_distance_vegetation<br/>141 s"]
  MB --> SD
  ME --> ST["straight_distance_ember<br/>68 s"]
  MB --> SM["settlement_masks<br/>34 s"]
  MV --> PI["patch_ids_vegetation<br/>27 s"]
  PI --> PA["patch_area_vegetation<br/>15 s"]
  PI --> EN["enclosure_vegetation<br/>137 s"]
  SM --> EN
  MB --> EN
  PI --> LB["patch labels (table)<br/>146 s"]
  LCM --> LB
  MV --> FS["focal share"]
  MV --> EL["edge length"]
  SM --> EL
  MV --> VS["distance vegetation to settlement"]
  SM --> VS
  MB --> VS
  UPRN["OS Open UPRN"] --> CL
  SD --> CL["sub-type classification<br/>(threshold sweep)"]
  PA --> CL
  EN --> CL
  LB --> CL
  FS --> CL
  EL --> CL
  VS --> CL
  CL --> ZS["zone summaries"]
  Z --> ZS
  ZS --> VA["validation"]
  FIRE["fire data<br/>IRS, LFB"] --> VA
  classDef slow fill:#f6d5cf,stroke:#b03a2e
  classDef planned stroke-dasharray:5 5
  class SD,ST,EN,LB,SAB slow
  class FS,EL,VS,CL,ZS,VA planned
```

The first 56-second step is the 5 km buffer of the study-area outline, slow because the full-resolution coastline has many vertices. Each step reads its inputs from file, so a step can rebuild without the steps beside it.

## Layers

The layers are GeoTIFFs in `data/derived/<run>/neighbourhood/`, except `lcm_tiled.tif`, which sits one level up. A layer, or band, is one per class set or size, as the table lists.

| Layer | Bands | Time | Speed |
| --- | --- | --- | --- |
| lcm_tiled | class, probability, purity | 8 s | quick |
| masks_base | built, barrier | 9 s | quick |
| masks_vegetation | 3 composites | 16 s | quick |
| masks_ember | 4 ember sets | 21 s | quick |
| surface_distance_vegetation | 3 composites | 141 s | slow |
| straight_distance_ember | 4 ember sets | 68 s | slow |
| settlement_masks | 1, 5, 25 ha | 34 s | quick |
| patch_ids_vegetation | 3 composites | 27 s | quick |
| patch_area_vegetation | 3 composites | 15 s | quick |
| enclosure_vegetation | 3 composites at 5 ha | 137 s | slow |
| patch labels | table, not a raster | 146 s | slow |

The patch labels are kept in the targets store, not as a file (`tar_read(vegetation_patch_labels)`). The straight-line ember distances are built but unused until spotting parameters are agreed.

Memory matters more than time. The run peaked at 42.8 GB. One surface-distance layer alone needs about 60% of the workstation's 64 GB, because terra keeps it in memory when it can. On the laptop (15 GB) the same layers take about six times as long, because terra works in chunks from disk.

## What a change reruns

| Change | Reruns | Time |
| --- | --- | --- |
| LCM file, study area or buffer | everything | 12.5 min |
| Zone file | zones, composition | under 1 min |
| Vegetation composites | vegetation masks and everything below them | about 8 min |
| Built or barrier classes | base mask, surface distances, settlements, enclosure | about 5 min |
| Minimum settlement sizes | settlements, enclosure | about 3 min |
| Island settlement size | enclosure | about 2 min |
| Ember sets | ember mask, straight distance | about 1.5 min |
| Label groups | labels | about 2.5 min |
| Patch connectivity (4 or 8) | settlements and all patch layers | about 6 min |
| Sweep values (d, thresholds) | nothing | 0 |

Two further cases:

- Editing a function in `R/` reruns every step that calls it.
- A changed class grouping also reruns the zonal composition, about 25 s.

The road problem on [Open questions](Open%20questions.md "id=01M8REABKRXRV97VXJ8YM4SJJE") changes the built mask, which is the most expensive kind of change. On England it means rerunning the surface distances.

## Roadmap to full deployment

Done:

1. Zonal composition per LSOA.
2. Masks and distances.
3. Patches, enclosure and labels.
4. Clip to the study area plus a 5 km buffer.
5. The London benchmark between the laptop and the local workstation.
6. The first Phase 1 run, checked in QGIS on 2026-12-13.

Still to do, roughly in order:

1. **Remaining neighbourhood layers (Phase 1, London SE):**
   - focal share
   - edge length
   - surface distance from vegetation to settlement: three more distance layers per composite, one per settlement size, so the run becomes slower again
2. **NoData as a barrier.** The buffered clip now exists, so this can go ahead. It changes the base mask, so it reruns the distances.
3. **Fixes that change the built mask, done together:** major roads classed as settlement, and perhaps a shape filter for ribbon development. Doing them before England avoids a second England rerun.
4. **Sub-type classification:**
   - rules for classic interface, intermix (including the wedge rule), isolated interface and islands
   - the threshold sweep over stored layers
   - OS Open UPRN for structures that LCM does not resolve
5. **Zone summaries:** each sub-type summarised to LSOAs (area, edge length, address counts).
6. **England timing test.** This can run at any point, since it measures memory and time, not results. London SE peaked at 42.8 GB on about 15% of England's cells, so England is expected to need tiles with about 1 km overlap. Patch area and enclosure do not tile, because patches cross tile edges, so those need another approach. England has about seven times the valid cells; whether time scales with them is what the test measures.
7. **Fire data:**
   - FoI IRS (England, LSOA-year) and LFB (London points)
   - harmonising pre-2021 incidents to LSOA 2021
8. **Validation (Phase 1):**
   - candidate definitions against fires in London SE
   - spatial block cross-validation
   - multiple-testing correction
   (see [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9"))
9. **England production run** with the chosen candidate definitions, then validation and exposure (RQ3) for England.
10. **Phase 2:** year-matched LCM (2007, 2015, 2019, 2022) and change over time (RQ4). Each year is a full run of its own.
