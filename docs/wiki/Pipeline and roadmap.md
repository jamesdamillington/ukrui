---
id: 01M9RC9KBDM0KX73J8DS3ZXZ51
order: 4500
status: current
owner: james.millington@kcl.ac.uk
summary: The layers the pipeline builds, what each depends on, how long each takes, what a change reruns, and the steps still to come before England.
paths:
  - Snakefile
  - src/ukrui/**
  - _targets.R
  - config/config.yml
---
This page covers the layers the pipeline builds (Python, run by the `Snakefile` since 2026-12-14; R's `_targets.R` reads its outputs as files) and what each one depends on. It gives how long each layer takes and which changes force a rebuild. It also sets out what remains between today and a full England run with validation. Why each layer exists is on [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"), and how cells are coded is on [Raster codes](RUI%20definition/Raster%20codes.md "id=01M8VP0KN7G1MP3X4QRWRMEYCD"). Terms are used as defined in the [Glossary](Overview/Glossary.md "id=01MABVS8VKAV81ZRJAXC51DGZR").

## Compute once, sweep cheaply

The pipeline splits work in two:

- **Slow, computed once per run.** These are the per-cell layers that need a whole-raster pass, such as distances, patches and enclosure. They are written to `data/derived/<run>/` and reused by every later step.
- **Cheap, applied many times.** These are the candidate thresholds: reach distance d, enclosure threshold, large-patch size and maximum island size. They are not in the pipeline yet, because they apply at the classification step. Testing hundreds of definitions then compares stored layers with numbers and recomputes no layer.

Minimum settlement size is the exception. Each candidate (0.4, 1, 5 and 25 ha) gets its own settlement layer, because a later layer (enclosure) is built from it.

Nothing is rebuilt on every run. Snakemake reruns a rule when its input files are newer than its outputs, or when its parameters (the slice of the config it uses) or its command change. It does not see edits inside `src/ukrui`, so after changing a step's code rerun it with `--forcerun <rule>`. R's targets then rebuild only what reads a changed file. (Until 2026-12-14 the raster stage ran in R targets, which tracked function code as well.)

## Order of creation

The figures are from the Python pipeline on London SE (london_se_rui_2022) on the laptop, 2026-12-14, with 4 cores. The run covered 31.0M valid cells and 9,701 LSOAs, and took 2 min 4 s in all (R: 12.5 minutes on the local workstation, 2026-12-13). Each layer is one job per band; times are summed over a layer's jobs, which run in parallel. Red boxes take over 30 s. Patch ids and area are one job per composite. Dashed boxes are not built yet.

```mermaid
flowchart TD
  LCMGB["GB LCM 2022<br/>25 m, 3 bands"] --> LCM
  FRS["FRS boundaries"] --> SA["study area"]
  SA --> SAB["study area + 5 km<br/>54 s"]
  SAB --> LCM["lcm_tiled<br/>2 s"]
  LSOA["LSOA 2021 BFC"] --> Z["zones<br/>13 s"]
  SA --> Z
  LCM --> CF["class fractions, confidence"]
  Z --> CF
  CF --> ZC["zone_composition.csv<br/>55 s with fractions"]
  LCM --> MB["masks_base<br/>2 s"]
  LCM --> MV["masks_vegetation<br/>4 s"]
  LCM --> ME["masks_ember<br/>5 s"]
  MV --> SD["surface_distance_vegetation<br/>33 s"]
  MB --> SD
  ME --> ST["straight_distance_ember<br/>33 s"]
  MB --> RD["roads<br/>10 s"]
  MB --> RL["road_lines<br/>10 s"]
  RL --> MV
  RL --> SM
  RD --> SM["settlement_masks<br/>5 s"]
  RD --> SA["settlement_patch_area<br/>2 s"]
  MV --> PI["patch_ids_vegetation<br/>8 s with area"]
  PI --> PA["patch_area_vegetation"]
  PI --> EN["enclosure_vegetation<br/>8 s"]
  SM --> EN
  MB --> EN
  PI --> LB["patch labels (table)<br/>10 s"]
  LCM --> LB
  MV --> FS["focal_share<br/>67 s"]
  LCM --> FS
  MB --> FV["focal_valid_fraction<br/>9 s"]
  FV --> CL
  PA --> EL["edge_sides, edge_largest_patch, edge_patch_id<br/>44 s"]
  SM --> EL
  PI --> EL
  SM --> VS["surface_distance_settlement<br/>58 s"]
  MB --> VS
  UPRN["OS Open UPRN"] --> CL
  SD --> CL["RUI type classification<br/>(threshold sweep)"]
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
  class SD,ST,SAB,ZC,FS,VS slow
  class CL,ZS,VA planned
```

The 54-second study-area step dissolves the FRS areas and buffers the outline by 5 km, slow because the full-resolution coastline has many vertices. Each step reads its inputs from file, so a step can rebuild without the steps beside it.

## Layers

Each layer is a VRT in `data/derived/<run>/neighbourhood/` stacking single-band GeoTIFFs in `neighbourhood/layers/<layer>/`; `lcm_tiled.tif` sits one level up. A band is one per class set or size, as the table lists. Times are Python's on London SE (laptop, 2026-12-14), summed over bands.

| Layer | Bands | Time | Speed |
| --- | --- | --- | --- |
| lcm_tiled | class, probability, purity | 2 s | quick |
| masks_base | built, barrier | 2 s | quick |
| masks_vegetation | 3 composites | 4 s | quick |
| masks_ember | 3 ember sets (4 until 2026-12-21) | 5 s | quick |
| surface_distance_vegetation | 3 composites | 33 s | slow |
| straight_distance_ember | 3 ember sets | 33 s | slow |
| surface_distance_settlement | 0.4, 1, 5, 25 ha | 58 s | slow |
| roads | built, road, barrier_line | 10 s each | quick |
| settlement_masks | 0.4, 1, 5, 25 ha | 7 s | quick |
| settlement_patch_area | one layer | 2 s (2026-12-21) | quick |
| patch_ids_vegetation | 3 composites | 8 s with area | quick |
| patch_area_vegetation | 3 composites | with ids | quick |
| enclosure_vegetation | 3 composites at 5 ha, with island tables | 8 s | quick |
| patch labels | table, not a raster | 10 s | quick |
| focal_share | 3 composites and urban, at 100, 250, 500 m | 67 s | slow |
| focal_valid_fraction | 100, 250, 500 m | 9 s | quick |
| edge_sides, edge_largest_patch, edge_patch_id | 3 composites x 4 settlement sizes | 44 s (22 s on 4 cores, 2026-12-21) | slow |
| nearest_settlement | index of the nearest settlement cell (0.4 ha) by surface distance, within the largest d | 9 s (2026-12-21) | quick |
| surface_distance_island | surface distance to the interface island patches of each island parameter set (36 per composite), within the largest d, for the level table | 5 s each, 108 jobs 2 min on 4 cores (2026-12-21) | quick |
| level codes | `layers/level_codes/<composite>.tif`: each cell's combination of test levels as a global code (uint32, 0 = not counted), with `<composite>__lookup.parquet` from code to levels; read in strips of 2,048 rows (2026-12-22) | London SE 29-74 s and 1.6-4.1 GB per composite; England 8-23 min and 5.5-17.6 GB; 131 MB for England's three | quick |
| level table | `outputs/<run>/level_table/<composite>.parquet`: area per LSOA of each combination of test levels, one exactextract pass of the level codes (2026-12-22); 2.0 million rows, 21 MB for the three composites on London SE | London SE 20-22 s and 0.7 GB per composite; England 2.0-2.4 min and 2.4-5.9 GB | quick |
| settlement_isolation | distance to a town of 100, 200, 300 ha, on settlements under 20 ha | 10 s (2026-12-21) | quick |
| edge_ratio | 3 composites at the intermix radius (500 m) | 17 s (2026-12-21) | quick |

The patch labels are written to `data/derived/<run>/vegetation_patch_labels.csv`, which R reads as the `vegetation_patch_labels` target. The straight-line ember distances are built but unused until spotting parameters are agreed. Focal share (2026-12-14) is the share of each vegetation composite, and of the masks in config `focal_extra_masks` (now LCM Urban, exploratory), among the valid cells of a circular window; `focal_valid_fraction` flags windows that are mostly NoData or beyond the raster edge. Each of its 12 jobs takes 4-7 s and up to 1.3 GB on London SE, so its memory estimate is set apart from the other layers'. On England (local workstation, 8 cores, 2026-12-14) the 22 new jobs (focal layers, the 0.4 ha settlement mask and the urban mask) took 2 min 36 s in all; focal share jobs took 23-39 s and peaked at 12.2-13.2 GB, within their 16.3 GB estimate, so focal share needs no tiling either. The 12 urban edge jobs on England took 29-33 s each and peaked at 13.2 GB (2 min 10 s for the run). The 4 settlement distance jobs on England took 97-144 s each, all at once, and peaked at 7.9 GB (2 min 26 s for the run).

Memory matters more than time. The run peaked at 42.8 GB; since every per-layer loop frees each layer's intermediates and temp files (`R/terra_temp.R`, 2026-12-14, since removed), the same run peaks at 21.9 GB with identical outputs, in 13.5 minutes. One surface-distance layer alone needs about 60% of the workstation's 64 GB, because terra keeps it in memory when it can. On the laptop (15 GB) the same layers take about six times as long, because terra works in chunks from disk.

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
7. The England timing test, 2026-12-13/14 (below).
8. The Python port and switch-over, 2026-12-14 (below).
9. Focal share in the pipeline, 2026-12-14.
10. Urban edge layers in the pipeline, 2026-12-14.
11. Surface distance from settlement, 2026-12-14: one layer per minimum settlement size, read at each composite's vegetation cells (vegetation within d of settlement). The roadmap had expected one per composite and size, but the distance spreads from settlement whatever the vegetation, so 4 layers suffice. On London SE, 10% of `veg_all` vegetation (157,000 ha) lies within 100 m of a 5 ha settlement.

### Python port (2026-12-14)

The raster stage was ported from R to Python (decided 2026-12-14, see [Overview](Overview.md "id=01M8RE9GB6K98HBZERW81STD40")), one stage at a time. Each stage was checked against R's outputs on London SE before the R raster code was deleted. Focal share was added to the pipeline afterwards (2026-12-14).

#### Why port

The reason was more efficient execution, in speed and memory, so that England and the parameter sweeps run on the machines the project has:

- **Speed:**
  - London SE takes about 2 minutes in Python, against 12.5 minutes in R on the same workstation.
  - England takes about 12 minutes. R spent 4 h 26 min on the surface distances alone and never finished.
  - numba compiles the custom cell loops (capped surface distance, enclosure, focal counts) to multi-threaded machine code.
- **Memory, so no tiling for England:**
  - numpy holds masks at 1 byte per cell and patch ids at 4, where terra held everything as 8-byte values and copied rasters on each operation.
  - R ran out of 64 GB labelling patches on England. In Python, no England job has needed more than 13.2 GB, so England runs whole, with no tiling or edge-merging code (see England timing test below).
- **Parallel sweeps:**
  - Each layer is one Snakemake job in its own process with a memory estimate, so independent layers run side by side within a memory limit (`--resources mem_mb`). Each composite, settlement size, radius and ember set is such a layer.
  - Adding a sweep value adds independent jobs, not a longer serial run. On England, the 12 focal share jobs ran 3 at a time within the 56 GB limit, about 30 s each.
  - The same jobs can go to an HPC cluster as job arrays if Phase 2 needs it.
  - R keeps the analysis, where its statistics packages are stronger (see [Overview](Overview.md "id=01M8RE9GB6K98HBZERW81STD40")).

#### Pipeline runner

- [The runner uses Snakemake, with one rule per layer (e.g. per vegetation composite) so independent layers can run in parallel within the memory limit.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="a plain Python script that skips steps whose outputs are newer than their inputs; one rule per stage"} (James Millington, in a Claude Code session, 2026-12-14.) Snakemake reruns a rule when its inputs or parameters change, and has cluster profiles for HPC job arrays.
- [Each rule runs its step in its own Python process (a command-line entry point to the step functions), not in Snakemake's own process.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="Snakemake run: blocks, which execute as threads of the main process"} (James Millington, in a Claude Code session, 2026-12-14.) Memory is freed after each job, and one failure does not stop the others. `--resources mem_mb` keeps memory-heavy jobs from running together, and cluster executors work unchanged.
- [Each layer is written as its own single-band GeoTIFF (under `neighbourhood/layers/<file>/`) and a VRT under R's file name stacks them with R's band names and style.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="multi-band GeoTIFFs as R writes them, which would need one rule per file or a second copy of each layer"} (James Millington, in a Claude Code session, 2026-12-14.) This gives one rule per layer without duplicating data and matches the tiles-plus-VRT design for HPC. R's `terra::rast()` reads VRTs.
- Each rule declares a memory estimate (`src/ukrui/resources.py`, fitted to the London SE and England benchmarks), so `snakemake --resources mem_mb=<limit>` runs as many jobs at once as fit. Snakemake logs per-job time and memory in `outputs/logs/benchmarks/<run>/`.
- [The study area stays a dissolve of the FRS boundaries, built once per run and cached by Snakemake.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="an ONS England country boundary for the England run; a dissolved file prepared outside the pipeline; shapely coverage_union_all()"} (James Millington, in a Claude Code session, 2026-12-14.) The England dissolve (200 s, 22.4 GB) reruns only when the boundaries, the buffer or the rule change. A country boundary would save little of that time, since the coastline still has to be buffered, and might shift clip edge cells against R.

#### Checking against R

- [While Python outputs are being checked against R's, they go to separate files marked as made by Python and never overwrite the R outputs; once the port is signed off this no longer matters.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="writing to the R output paths"} (James Millington, in a Claude Code session, 2026-12-14.) This lets the two be reviewed side by side in QGIS.
- [Python writes into R's folders with `_py` added to each file name (config `output_suffix`, set to empty once the port is signed off), tags each GeoTIFF with producer, git commit, run and time, and copies R's `.qml` style to the `_py` name so both open styled alike; the comparison writes a per-band summary CSV and, for bands that differ, Python-minus-R difference rasters (NoData where they agree) in `<run>/comparison/`.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="a separate Python folder with R's file names"} (James Millington, in a Claude Code session, 2026-12-14.)
- `analysis/compare_outputs.py` (functions in `src/ukrui/compare.py`, tested) compares every output of a run with a reference. It writes to `<run>/comparison/`: per-band and per-table summaries, reach and spotting threshold flips, and difference rasters for QGIS. Since the switch-over it compares a trial run (`output_suffix: "_py"`) with the current outputs.

#### Results on London SE

- The clip, zones (the same 9,701 LSOAs) and masks are identical to R's. Zone composition matches to float32 rounding (relative difference at most 1.5e-7).
- Settlement masks, patch area, enclosure and class-group labels (all 40,397 patches) are identical, and patch ids pick out the same patches one-to-one.
- Surface distances are identical within the 2,500 m cap, and no cell crosses a reach threshold.
- Straight distances differ only where R's `terra::distance` overestimates. Most differences are under 1 mm (float rounding). In 0.04-0.07% of valid cells the difference is larger, always with R's value higher: up to 5.2 m for the conifer sets and 6.8 m for the woodland sets. This moves 2 cells across the 200 m spotting distance for each woodland set.
- On 4 cores the whole run takes 2 min 4 s on the laptop and 2 min 38 s on the local workstation. The neighbourhood stage alone takes 32 s, against about 13 minutes for R. The largest layer job peaks at 2.0 GB.

#### Results on England

- `england_rui_2022` on the local workstation takes 12 min 21 s with 8 cores and a 56 GB limit (15 min 45 s with 2 cores). R took 4 h 26 min for surface distances alone, then ran out of memory in patch labelling.
- Layer jobs peak at 7-11 GB. The serial steps take most of the time: study area 3 min 17 s (21.8 GB), zone selection about 2 min 20 s and zone composition about 6 min.
- The clip and masks are identical to R's. Surface distances are within 1.7 mm, with no reach-threshold flips. James checked the outputs in QGIS and found nothing wrong.
- England therefore needs no tiling for the current layers.

#### Switch-over

- [The Python port is accepted: Python becomes the only producer of raster outputs, under R's file names (`output_suffix` set to empty), R's targets read them as files, and the R raster code is deleted before any new layer is built.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="building new layers first and switching over later"} (James Millington, in a Claude Code session, 2026-12-14.)
- R's outputs and targets stores are archived in `data/archive/r_raster_*_2026-12-14.tar`, kept outside the repository. The last commit with the R raster code is tagged `r-raster-final`. The R raster code and the one-off comparison and benchmark scripts were then deleted.

### Still to do

Roughly in order. [The Phase 1 work on London SE comes before tiling for England, which waits until validation shows which layers are needed.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="building tiled England processing now; doing both together"} [JM](https://console.nimbalyst.com/app/cite/claude-code/aef7525a-c65a-4870-890c-c3086b7e33b3/answer/toolu_016Z7ZZNRRVpFaQ2YShH46sb%7E0 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-14T09:10:59.319Z ctx='answering The England test showed the pipeline does not fit without tiling %28surface…' quote='Phase 1 first %28Recommended%29'") [The remaining neighbourhood layers come before the fixes to the built mask (roads, NoData as a barrier).]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="the roads diagnostic first; NoData as a barrier first"} [JM](https://console.nimbalyst.com/app/cite/claude-code/aef7525a-c65a-4870-890c-c3086b7e33b3/answer/toolu_016Z7ZZNRRVpFaQ2YShH46sb%7E3 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-14T09:10:59.319Z ctx='answering Next Phase 1 task: the major-roads-as-settlement diagnostic %286b%29 is queued,…' quote='Remaining layers first'")

1. **Remaining neighbourhood layers (Phase 1, London SE):** done 2026-12-14 (focal share, urban edge, surface distance from settlement; Done items 9-11).
2. **NoData as a barrier:** done 2026-12-15 (config `nodata_barrier`). It changes only the surface-distance path search, not the base mask, so only the surface distances (vegetation and settlement) rerun: 34 s on London SE (laptop). See [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5") for its effect.
3. **Fixes that change the built mask, done together:** major roads classed as settlement, and perhaps a shape filter for ribbon development. Doing them before England avoids a second England rerun. Major roads as land cover in the pipeline 2026-12-15 (config `neighbourhood: roads`, rule `roads`, `ukrui.roads`): it splits LCM built land into `roads/built` and `roads/road`, and settlement masks form from `roads/built`, so settlements, settlement distances, urban edge and enclosure all rerun (43 s on London SE, laptop; roads job 10 s, 2.1 GB). On London SE 4,721 ha of built land becomes road; 5 ha settlements go from 2,949 to 2,923 (319,496 ha, was 324,080 ha). `enabled: false` restores the LCM built mask. The ribbon rule replaced a separate shape filter (see [Major roads](RUI%20definition/Major%20roads.md "id=01M9WQKGMA4XNMJD61G587H7R5")). Road barriers to surface spread followed the same day (config `roads: barrier`, rule `road_lines`; effect on [Major roads](RUI%20definition/Major%20roads.md "id=01M9WQKGMA4XNMJD61G587H7R5")): the barrier and vegetation masks now depend on the road lines, so almost every layer reruns (1 min 35 s on London SE, laptop; road lines job 10 s, 0.7 GB). England rerun 2026-12-15 on the local workstation: 13 min 13 s for every layer (8 cores, 56 GB limit); roads job 2 min 25 s and 13.3 GB, road lines 30 s and 2.3 GB, so the largest job is still the study area (21.8 GB). England has 15,428 ha of built land relabelled road and 503,052 barrier line cells; the largest veg_all patch is 1,584,273 ha even with barrier roads, so the countryside stays out of islands through max_island_ha. Water bridging, decided 2026-12-21 (see [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"), Setting axis), also changes how settlements form: built patches are joined across water up to 100 m (`ukrui.settlements.water_bridges()`). Wired into the pipeline 2026-12-22: config `water_bridge_m` (100; 0 turns it off) and `water_bridge_groups` ([water]); a new mask layer `masks_water/water`; and the three rules that size settlements (`settlement`, `settlement_area`, `isolation`) take the mask and the gap, so changing the gap reruns them. The gap must be a whole number of closing-radius cells (a multiple of 50 m at 25 m cells), so the gap bridged is the one configured. On London SE this reruns 167 jobs: every settlement layer and everything built on them (edges, edge ratio, enclosure, nearest settlement, settlement distances, island distances, zone tables, level table), but not vegetation masks, vegetation distances or focal layers. London SE rerun 2026-12-22 on the laptop (167 jobs, 8 min 13 s). Before it, `analysis/map_rui_types.py` (and the shared `default_isolated()` in `analysis/map_intermix.py`) was changed to read settlement area, isolation and edge ratio from the pipeline's layers instead of relabelling built land itself, so the four-type maps can never size settlements differently from the level table; on the unbridged outputs it reproduced the earlier maps cell for cell. After the rerun, settlement types still match the level table in every LSOA (`compare_level_types.R`), and bridging changes the type of 372 ha of cells with veg_all (281 ha veg_no_arable, 75 ha veg_seminatural), mostly one new island near Weybridge and intermix becoming classic in Thames towns. England rerun 2026-12-22 on the local workstation (Snakemake 1 h 49 min, then R targets, the four-type maps and `compare_level_types.R`): settlement types match the level table in every LSOA for all three composites, vegetation ties move 0.05-1.1% of each type as before, and bridging moves England's settlement types by under 0.7%. The size levels for the setting axis (one size column for classic, isolated and setting sizes) were rerun on England the same day; the comparison was unchanged. 0 and 150 m are separate sensitivity runs.

[Settlement code moved out of `ukrui.patches` into a new `ukrui.settlements` (settlement masks, water bridges), and vegetation enclosure into `ukrui.islands`, the only rule that uses it; `ukrui.patches` keeps patch labelling, patch area and class-group shares. One circle, `ukrui.focal.disk()`, replaces four copies (focal windows, road footprints, water bridges, an analysis script).]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-22 over="keeping settlements and enclosure in one 517-line patches module"} (James Millington, in a Claude Code session, 2026-12-22, accepting suggested moves.) Still to do from the same review: `pipeline._read_layer()` and `_bounds()` into `ukrui.io`; `intermix.label_vegetation()`, which serves every RUI type, out of `intermix`; and delete plural wrappers used only by their tests (`surface_distances`, `straight_distances`, `focal_valid_fractions`, `class_masks`, `base_masks`).
4. **Sub-type classification:**
   - Next (2026-12-16): edge ratio for intermix mapped at 100, 250 and 500 m on London SE (exploratory, not yet a pipeline layer); to be checked in QGIS, then the intermix and classic rules ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")).
   - rules for classic interface, intermix (wedge rule deferred, to be looked at with road, rail and river corridors), isolated interface and islands: all four built by 2026-12-18 in exploratory scripts (`ukrui.intermix`, `ukrui.isolated`, `ukrui.classic`, `ukrui.islands`), with first four-type maps of London SE and England from `analysis/map_rui_types.py` (`exploration/rui_types__<composite>__d100m__classic<S>ha.tif` and `rui_types_area.csv`); not yet pipeline rules
   - the threshold sweep over stored layers
   - OS Open UPRN for structures that LCM does not resolve
5. **Zone summaries:** each RUI type summarised to LSOAs (area, edge length, address counts). Started 2026-12-15 with islands: the enclosure step writes `vegetation_patch_sides.csv` (area and perimeter sides of each patch) and, from 2026-12-18, `vegetation_patch_road_pairs.csv` (which patch each road side looks across to, for the island groups) and rule `patch_areas` writes `outputs/<run>/zone_patch_area.csv` (area of each patch within each LSOA, cells weighted by zone coverage; 19 s per composite on London SE). R joins the two by composite and patch id and sums island area per LSOA for each definition, so no raster is written per definition. Per-composite tables are intermediate files under `neighbourhood/layers/`; `outputs/<run>/` holds only the tables R reads. Classic interface tables added 2026-12-21, for each classic minimum settlement size S (`classic_min_settlement_ha`, 20, 50, 100 ha): `zone_edge.csv` (rule `zone_edge`: urban edge in metres per LSOA and the vegetation patch it faces, from settlement patches of at least S, so R can count edge facing an island as island edge and edge facing a patch of at least L that is not an island as classic edge), `zone_settlement_area.csv` (settlement area of patches of at least S per LSOA, the denominator for edge per settlement area) and `zone_classic_levels.csv` (rule `zone_classic`: settlement area per LSOA by the largest vegetation patch size L, from any patch to 500 ha, within each surface reach d; classic settlement under L is the sum of rows with `large_patch_ha` of at least L). Type order is applied in R, not in these tables. In R (`R/classic.R`), `classic_settlement_area()` sums the classic levels for one d, S and L, and `edge_by_type()` splits a zone's edge into island, classic and other edge given the island patches of a definition, which come from the R island rule, `island_patches()` in `R/islands.R` (2026-12-21). It gives the same island patches as `ukrui.islands` for all 36 island parameter sets on London SE (`analysis/compare_island_rule.R`). Type order needs each cell's results for all four tests together, which the separate tables lose. Two ways were weighed on 2026-12-21: (A) classify cells for each definition in Python and summarise each to zones, or (B) code every cell once by the level each test reaches and write per zone the area of each combination of levels, leaving type order to R for any definition. [Option B is used: one level table per composite, with type order applied in R for any definition.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-21 over="(A) classifying cells for each definition in Python"} B's table was measured before choosing. Built 2026-12-21 as rule `level_table` (`ukrui.levels`): per composite, `outputs/<run>/level_table/<composite>.parquet` and `<composite>__island_sets.csv`, which names the island parameter sets behind each `island_<k>` column (sets giving the same island patches share a column: 27 of 36 for veg_all and veg_no_arable, 9 for veg_seminatural on London SE). Settlement rows (kind `settlement`) hold each cell's levels; vegetation rows hold their nearest settlement cell's levels (255 if none within the largest d), their own `veg_reach` and `in_island_<k>`. The isolated levels count distances strictly exceeded (254 for settlements too large to be isolated) and `nearby_far` holds the optional nearby-settlement condition, which uses at least. Zones use exactextract coverage, so on London SE it has 2.0 million rows against 1.88 million in the cell-centre measurement. Its classic settlement area equals `zone_classic_levels.csv` in every zone for every S, d and L tested. In R, `rui_type_area()` (`R/rui_types.R`) applies type order to it for one definition, a named list of one value per parameter (each must be a swept value); `default_definition()` builds the default from the config, including the provisional defaults d 100 m, L 50 ha and S 50 ha (config `default_reach_distance_m`, `default_large_patch_ha`, `default_classic_min_settlement_ha`, added 2026-12-21). Target `rui_types_default` gives it for each composite in 1.8 s. Against the four-type maps of `analysis/map_rui_types.py` (`analysis/compare_level_types.R`), settlement area per type matches in every LSOA for all three composites; vegetation totals match, but 0.1-1% of each vegetation type's area moves between types, mostly from intermix and island to classic (about 350 ha net for veg_all), as expected from vegetation cells tied for nearest settlement: the maps settle ties by type order, the level table by the `nearest_settlement` layer. On London SE (`analysis/measure_level_table.py`; zones by cell centre; all three composites; reach, S, town distance, share, ratio and island levels; vegetation cells carrying their own reach and island-patch levels plus their nearest settlement cell's) it has 1.83 million rows (8 MB as Parquet) with the default island set, and 1.88 million rows (27 MB) with all 36 island sets, which reduce to 27 distinct sets of island patches. Levels of neighbouring cells move together, so a zone holds a median of about 7-26 combinations per composite and kind of cell. Building it took 3 minutes and 9 GB with all island sets; an England version would need to work in strips to stay within memory. On London SE the three took 3 minutes in all (classic 79 s and 2.9 GB per composite). England run 2026-12-21 on the local workstation, with all the new layers, zone tables and level tables: 151 jobs in 1 h 41 min. The R island rule gives the same island patches as Python (1,522,344 patches over 36 sets), and settlement area per type from the level table matches the four-type maps in every LSOA; vegetation ties move about 0.13% of all vegetation between types, net, the same rate as London SE.
   **Comparing sweep results visually** (plan agreed 2026-12-15, James Millington, in a Claude Code session). `data/derived/<run>/` holds the rasters and patch tables everything is built from; `outputs/<run>/` holds zone-level summaries for R. No raster is written per definition. Three kinds of view, built once the four RUI type rules exist:
   - Agreement maps, the main sensitivity tool (RQ1): for each cell or LSOA, the share of definitions that call it RUI or a given RUI type, overall and split by one parameter at a time. One raster or LSOA column covers the whole sweep and shows where the RUI is robust and where it depends on parameter choices.
   - Single definitions at pixel level: QGIS raster calculator expressions over the stored layers, without writing files. Patch-level rules then need per-cell layers (the island settlement-share floor beside enclosure); per-definition rasters are written only for the definitions validation selects.
   - LSOA comparisons from the tables: choropleths per definition (ggplot facets, or a FlatGeobuf with one column per definition for QGIS) and the spread of RUI share across definitions per LSOA.
   So the classification code should treat a definition as a named set of parameters it loops over, with a per-cell or per-zone pass/fail result that can be counted, not as separate scripts.

   **Zone sets (planned 2026-12-22).** Definitions are to be compared across zone sets, first LSOAs and BNG squares of 1 km and 500 m (reasons on [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9"), Zones and the MAUP). Today a new zone set would rerun the whole level table, about 28 minutes and 20 GB per composite on England, most of it spent working out each cell's levels, which do not depend on the zones. [The level table is split in two: a levels step per composite writes each cell's combination of test levels once, as a raster of global combination codes with a lookup table, and a zone-levels step per composite and zone set sums that raster into zones.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-22 over="rerunning the whole level table for each zone set"} A new zone set then takes minutes (one exactextract pass, or block sums for squares aligned to the 25 m cells), and a cell map for any single definition is a reclassification of the code raster. The code raster turned out far smaller than the 2.5 GB per composite first guessed: 131 MB for England's three composites, compressed. Steps:
   1. Split the level table (design first, then code and tests); the LSOA table must come out identical on London SE and on England. Done 2026-12-22 (rules `level_codes` and `level_table`; `ukrui.levels.level_codes()` and `zone_level_table()`). `analysis/compare_level_tables.py` found the new tables identical to the old on London SE and on England (rows, levels and island sets the same; areas within 4e-16 relative, from summing in another order), and the one-step code was then deleted. On England the six jobs took 25 minutes (the old step about 28); a new zone set now reruns only the zone step, about 2-2.5 minutes and at most 6 GB per composite. The strip height became 2,048 rows, a multiple of the 256-row GeoTIFF tile, so each strip writes whole tile rows.
   2. Zone sets in the config (name, source, ID field, selection rule) and in the pipeline: the zones and zone-levels rules, and `zone_composition` for the share of valid cells, run per zone set; the other zone tables stay LSOA-only for now. [Zone-set tables go under `outputs/<run>/zones/<zone set>/`, and the LSOA tables move there too (`zones/lsoa/`), with the R targets updated.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-22 over="leaving the LSOA tables where they are and putting only new zone sets under zones/"} Squares are counted within England only (decided on [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9"), Zones and the MAUP). Done 2026-12-22 (commit bed6105): config `zone_sets` (`lsoa` from the LSOA file; `bng_1km` and `bng_500m` generated by `ukrui.zone_sets` with OS grid references such as TQ3080 and TQ3080NE), with a list and a `primary_zone_set` per run. Rules `select_zones` and `square_zones` write `data/derived/<run>/zones/<set>.gpkg`; `zone_composition` and `level_table` write to `outputs/<run>/zones/<set>/`; the LSOA-only tables moved to `zones/lsoa/` (`analysis/move_to_zone_sets.py` moved the existing files, so nothing was rebuilt), and the island-sets CSVs sit beside the level codes. England has 133,414 squares of 1 km (7,618 clipped at the coast or border) and 528,747 of 500 m (17,287 clipped). The new sets took 10 minutes on England on 4 cores (square zones 10-22 s; zone composition 2.7 and 8.8 min; level tables 1-4 min and up to 7.7 GB per composite) and 1.5 minutes on London SE. Each composite's settlement and vegetation totals agree across the three sets (squares exactly; LSOAs within 2.7 ha, their boundaries not following the study area's), and the R results for the default definition are unchanged.
   3. R targets over zone sets; `rui_type_area()` and `rui_setting_area()` per zone set. Done 2026-12-22 (commit e290c4e): `_targets.R` branches over zone sets and composites (dynamic branching, one branch per level table), so each branch reads one table and keeps only its per-zone result; the tables no longer enter the targets store. Results of all sets are stacked with `zone_set` and `zone_id` (`R/zone_sets.R`): targets `zone_composition_sets`, `rui_types_sets` and `rui_setting_sets`. `zone_composition`, `rui_types_default` and `rui_setting_default` remain for the primary zone set under its own ID column, identical to before on London SE and England. Under the default definition, each composite's area per kind agrees across LSOAs and both square sizes to within 0.8 ha on England. England: 4 min 4 s and 16.6 GB peak (the largest branch, 500 m veg_all, 7.3 million rows, takes 20-26 s); London SE 32 s and 3.3 GB.
   4. The first sweep in R, reduced per zone as it runs (mean and spread of each type's area share, share of definitions giving each type), so the full long table is never stored. Done 2026-12-22 (commit 593ea6b). [Sweep v1 varies reach d, classic minimum settlement size S, island enclosure and intermix vegetation share within each composite; every other parameter stays at its default.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-22 over="sweeping every parameter at once"} Swept values: d 25, 50, 75, 100, 125, 250, 500 m; S 20, 50, 100 ha; enclosure 0.7, 0.75, 0.8; intermix share 0.5, 0.55, 0.6, 0.65. Held at their defaults, though the level table holds every swept value: large patch size L 50 ha (also 0, 100, 500), island floor 0 (0.25, 0.5), maximum island size 2,000 ha (500, 1,000, 2,500), isolated town size 200 ha (100, 300) and distance 5 km (2, 10 km), intermix edge ratio 2 (1.5, 3). Adding one of these to `sweep: parameters` reruns only the sweep targets, but multiplies the number of definitions and the run time. Outside the sweep: the setting axis (the sweep gives the four RUI types only; setting is computed for the default definition), water bridging (0 and 150 m need their own pipeline runs) and spotting (not yet in any rule). That is 252 definitions per composite (config `sweep: parameters`), each a named parameter set (target `sweep_definition_table`); the default definition is number 127. `R/sweep.R` prepares each level table once and types every definition with integer codes and `rowsum`, about 0.12 s per definition on 0.82 million rows (`rui_type_area()` takes 1-1.4 s). Per zone it keeps running mean, sd, minimum and maximum area of each kind and type and the share of definitions giving it any area (target `sweep_zones`, rows with no area under any definition dropped), plus England-wide totals per definition (`sweep_totals`). Checks: the defaults are unchanged and the default definition's totals equal `rui_types_sets` exactly, on London SE and England. England: 32 min 46 s and 16.8 GB peak (branches 1-6 min; 3.7 million zone rows, 2.4 million of them 500 m squares); London SE 4 min 54 s and 3.1 GB.

   **First look at sweep v1 (2026-12-23).** `analysis/sweep_summary.R` reduces the sweep targets to small tables in `outputs/<run>/sweep_summary/` (run where the targets store is; 17 s on England), `analysis/figure_sweep.R` and `analysis/figure_sweep_variance.R` draw figures from them on the laptop, and `analysis/map_sweep_agreement.R` maps agreement per zone (PNGs, and `exploration/sweep_agreement__<zone set>.fgb` for QGIS; 11 min on England). Observed on England, not yet interpreted:
   - Reach d moves every RUI type more than the other three parameters. Island settlement grows from about 43,000 ha at d 25 m to 780,000 ha at d 500 m (veg_no_arable; 186,000 ha at the default), taking settlement from the other types because island comes first in type order; classic and intermix level off or fall beyond 250 m.
   - Splitting the variation in total area over the 756 definitions (3 composites x 252; a balanced analysis of variance): the composite accounts for most of it for isolated (70%), intermix (63%) and classic (48%) settlement, d for island settlement (72%) and for isolated and intermix vegetation (53-58%), and composite x d for 10-24% of vegetation types. S, enclosure and intermix share each account for under 5%: they mostly move area between types.
   - Agreement between definitions is measured two ways, in zones where at least one definition allocates the type: strict, the share of zones where every definition does; and average, the mean share of definitions that do. [Average agreement is the per-zone measure that is mapped, with strict agreement shown beside it in the summary figure.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-23 over="strict agreement only"} (James Millington, in a Claude Code session, 2026-12-23: it makes more sense when mapping all zones, to find disagreements to examine at cell resolution.) Agreement is highest in LSOAs and lowest in 500 m squares; classic interface agrees least, widely so in the north and south-west.
   - [RUI types have one set of colours everywhere, figures and QGIS styles alike: Island #6a4ce2, Isolated #00b894, Intermix #f2a600, Classic #ec4647, vegetation as 50% tints; maps of a value for one type use a ramp from a pale tint to the type's colour; other figures use magma.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-23 over="the earlier QGIS colours (purple, brown, orange, red), which fail a colour-vision-deficiency check (classic and isolated nearly identical)"} [Figures label the RUI types Island, Isolated, Intermix and Classic.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-23 over="the long names (interface island, classic interface)"} (James Millington, in a Claude Code session, 2026-12-23.)

   [The composite effect is examined next, in this order: RUI types of each cell under each composite for the default definition (a heatmap of area moving between types, a change map, and the vegetation added by LCM class group); the ratio of RUI area under veg_no_arable to veg_seminatural per FRS area, mapped, to see whether one England-wide composite suits every region; each definition's area under one composite against another, coloured by d; then cell-level agreement rasters per composite (modal type, its share, ever and always RUI).]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-23 over="RUI settlement area by setting class under each composite, left for the setting work"} (James Millington, in a Claude Code session, 2026-12-23.)
   5. Checks: RUC 2021 against the setting classes (LSOAs), GHS-SMOD cells as their own zone set, and the published Schug map summarised to each zone set.
6. **Tiling for England**, if needed: the Python pipeline runs England without it (see the Python port above and the timing test below).
7. **Fire data:**
   - FoI IRS (England, LSOA-year) and LFB (London points)
   - harmonising pre-2021 incidents to LSOA 2021
8. **Validation (Phase 1):**
   - candidate definitions against fires in London SE
   - spatial block cross-validation
   - multiple-testing correction
   (see [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9"))
9. **England production run** with the chosen definitions, then validation and exposure (RQ3) for England.
10. **Phase 2:** year-matched LCM (2007, 2015, 2019, 2022) and change over time (RQ4). Each year is a full run of its own.

## England timing test

Run `england_rui_2022` on the local workstation, 2026-12-13/14: England's FRS areas plus a 5 km polygon buffer, 23,321 x 26,489 cells (618M, 11.6 times London SE) and 33,755 LSOAs. It was first run in R; the Python port then ran it in full (see "Python port" above).

### R run

Built in two stages: the surface distances first, then the rest. terra worked in chunks from disk rather than in memory.

| Step | Time | Note |
| --- | --- | --- |
| Clip and buffer | 3.2 min | 23 GB peak |
| Masks (veg, base, ember) | 12 min | |
| Class fractions, confidence | 2.3 min | |
| Surface distances (3 layers) | 4 h 26 min | 4.2 GB peak |
| Patch ids | failed | out of memory |

- **Chunked `gridDist` works but is slow.** It ran on about two cores, limited by CPU, not disk: it ran at the same speed with temp files on the SSD or the HDD.
- **Temp space grew without limit.** About every 52 s it wrote a 1.7 GB intermediate file and kept them all until the layer ended, so temp grew by about 2 GB a minute and peaked at about 440 GB. A first attempt with temp on the 1 TB system SSD was stopped after 1.5 hours to keep the disk from filling.
- **Patch labelling ran out of memory.** The kernel killed `get_patches()` on the first England vegetation layer at 64 GB, about 7 minutes into the second stage. Enclosure, labels and settlement masks were not reached.
- **Lessons for R (now history):** put terra's temp directory on a large disk, set from the config or environment, and clear temp files and call `gc()` after each layer. [Both fixes are made now, ahead of tiling.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="leaving them until the tiling work"} [JM](https://console.nimbalyst.com/app/cite/claude-code/aef7525a-c65a-4870-890c-c3086b7e33b3/answer/toolu_016Z7ZZNRRVpFaQ2YShH46sb%7E2 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-14T09:10:59.319Z ctx='answering Should I make the two small code fixes from the test now: terra temp folder set…' quote='Yes, now %28Recommended%29'")

### Tiling question

[How should England be split into tiles that fit in memory, given that distances tile with about 1 km overlap (exact for d up to 125 m and S up to 200 m) but patch ids, patch area and enclosure need patches merged across tile edges or another way of finding patches?]{open by="James Millington" email=james.millington@kcl.ac.uk} [JM](https://console.nimbalyst.com/app/cite/claude-code/aef7525a-c65a-4870-890c-c3086b7e33b3/answer/toolu_016Z7ZZNRRVpFaQ2YShH46sb%7E1 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-14T09:10:59.319Z ctx='answering Patch layers %28ids, area, enclosure%29 cannot be tiled naively because patches…' quote='Decide later'") James chose to decide this when England is next on the roadmap (2026-12-14). Options considered:

- **Wide-overlap tiles** (for example by FRS area, with 5-10 km overlap). Patch areas are exact for every threshold in use (2,500 ha at most), except for patches that touch a tile's outer edge, which are flagged as "at least" their measured area.
- **Tiles with edge merging.** Label patches per tile, then join ids across tile edges. Exact, but more code.
- **A leaner labeller**, such as `scipy.ndimage.label` (32-bit integers, about 2.5 GB for England). Exact and wall-to-wall. This is the route taken, as part of the move of the whole raster stage to Python.

### Python results

On the local workstation, 2026-12-14, with every input held in memory:

- **Patch labelling:** `scipy.ndimage.label` plus `bincount` area labelled all three England vegetation layers in 30 s, peaking at 9.8 GB. On London SE it found the same patches and areas as R, at about 0.5 s per layer against R's 43.6 s for three.
- **Whole patch stage** (settlements at three sizes; ids, area, enclosure and labels for three composites): 2 min 6 s on England, peaking at 17 GB. On London SE it is identical to R's, in about 12 s against 8.4 minutes.
- **Distance stage:** 7 min 16 s on England, peaking at 25.6 GB. Surface distances took 3 min 6 s for three composites (R: 4 h 26 min); straight distances about 1 minute per ember set. Within the 2,500 m cap they differ from R's by at most 1.7 mm (R worked in chunks), with the same NoData and Inf cells and no reach-threshold flips.

England therefore needs no tiling for the layers built so far. Tiling would matter again only on smaller machines or for GB-wide or multi-year runs. [Tiling stays open: the remaining layers and steps (focal share, NoData as a barrier, roads, edge length, zone summaries, classification) are built and tested first, and whether England needs tiling is confirmed once their memory use on England is known.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="closing the question now as not needed"} (James Millington, in a Claude Code session, 2026-12-14.)
