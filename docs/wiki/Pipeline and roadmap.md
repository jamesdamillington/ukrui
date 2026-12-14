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
This page covers the layers the pipeline builds (Python, run by the `Snakefile` since 2026-12-14; R's `_targets.R` reads its outputs as files) and what each one depends on. It gives how long each layer takes and which changes force a rebuild. It also sets out what remains between today and a full England run with validation. Why each layer exists is on [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"), and how cells are coded is on [Raster codes](RUI%20definition/Raster%20codes.md "id=01M8VP0KN7G1MP3X4QRWRMEYCD").

## Compute once, sweep cheaply

The pipeline splits work in two:

- **Slow, computed once per run.** These are the per-cell layers that need a whole-raster pass, such as distances, patches and enclosure. They are written to `data/derived/<run>/` and reused by every later step.
- **Cheap, applied many times.** These are the candidate thresholds: reach distance d, enclosure threshold, large-patch size and maximum island size. They are not in the pipeline yet, because they apply at the classification step. Testing hundreds of definitions then compares stored layers with numbers and recomputes no layer.

Minimum settlement size is the exception. Each candidate (1, 5 and 25 ha) gets its own settlement layer, because a later layer (enclosure) is built from it.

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
  MB --> SM["settlement_masks<br/>5 s"]
  MV --> PI["patch_ids_vegetation<br/>8 s with area"]
  PI --> PA["patch_area_vegetation"]
  PI --> EN["enclosure_vegetation<br/>8 s"]
  SM --> EN
  MB --> EN
  PI --> LB["patch labels (table)<br/>10 s"]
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
  class SD,ST,SAB,ZC slow
  class FS,EL,VS,CL,ZS,VA planned
```

The 54-second study-area step dissolves the FRS areas and buffers the outline by 5 km, slow because the full-resolution coastline has many vertices. Each step reads its inputs from file, so a step can rebuild without the steps beside it.

## Layers

Each layer is a VRT in `data/derived/<run>/neighbourhood/` stacking single-band GeoTIFFs in `neighbourhood/layers/<layer>/`; `lcm_tiled.tif` sits one level up. A band is one per class set or size, as the table lists. Times are Python's on London SE (laptop, 2026-12-14), summed over bands.

| Layer | Bands | Time | Speed |
| --- | --- | --- | --- |
| lcm_tiled | class, probability, purity | 2 s | quick |
| masks_base | built, barrier | 2 s | quick |
| masks_vegetation | 3 composites | 4 s | quick |
| masks_ember | 4 ember sets | 5 s | quick |
| surface_distance_vegetation | 3 composites | 33 s | slow |
| straight_distance_ember | 4 ember sets | 33 s | slow |
| settlement_masks | 1, 5, 25 ha | 5 s | quick |
| patch_ids_vegetation | 3 composites | 8 s with area | quick |
| patch_area_vegetation | 3 composites | with ids | quick |
| enclosure_vegetation | 3 composites at 5 ha | 8 s | quick |
| patch labels | table, not a raster | 10 s | quick |

The patch labels are written to `data/derived/<run>/vegetation_patch_labels.csv`, which R reads as the `vegetation_patch_labels` target. The straight-line ember distances are built but unused until spotting parameters are agreed.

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

The raster stage is being ported from R to Python (decided 2026-12-14, see [Overview](Overview.md "id=01M8RE9GB6K98HBZERW81STD40")), one stage at a time, each checked against the R outputs on London SE: a benchmark of patch labelling first, then the patch stage, a capped surface distance, masks, focal share, the clip and zonal summaries, then a Python pipeline runner, before the R raster code is deleted. The steps below still apply, but new raster layers are built in Python. Focal share was written and tested in R on 2026-12-14 and is not wired into the pipeline; its tests become the cases the Python version must pass. By 2026-12-14 the patch stage, distances, masks, focal share, clip, zone selection and zone composition were ported; on London SE the clip, zones and composition match R (see [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")), taking about 53 s for the buffer and clip, 9 s for zone selection and 46 s for composition on the laptop. Next is the Python pipeline runner. [The runner uses Snakemake, with one rule per layer (e.g. per vegetation composite) so independent layers can run in parallel within the memory limit.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="a plain Python script that skips steps whose outputs are newer than their inputs; one rule per stage"} (James Millington, in a Claude Code session, 2026-12-14.) Snakemake reruns a rule when its inputs, code or parameters change, as targets does, and has cluster profiles for HPC job arrays. [While Python outputs are being checked against R's, they go to separate files marked as made by Python and never overwrite the R outputs; once the port is signed off this no longer matters.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="writing to the R output paths"} (James Millington, in a Claude Code session, 2026-12-14.) This lets the two be reviewed side by side in QGIS. [Python writes into R's folders with `_py` added to each file name (config `output_suffix`, set to empty once the port is signed off), tags each GeoTIFF with producer, git commit, run and time, and copies R's `.qml` style to the `_py` name so both open styled alike; the comparison writes a per-band summary CSV and, for bands that differ, Python-minus-R difference rasters (NoData where they agree) in `<run>/comparison/`.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="a separate Python folder with R's file names"} (James Millington, in a Claude Code session, 2026-12-14.) The London SE comparison runs on the laptop, where the R outputs and QGIS already are. [Each layer is written as its own single-band GeoTIFF (under `neighbourhood/layers/<file>/`) and a VRT under R's file name stacks them with R's band names and style.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="multi-band GeoTIFFs as R writes them, which would need one rule per file or a second copy of each layer"} (James Millington, in a Claude Code session, 2026-12-14.) This allows one rule per layer without duplicating data, matches the tiles-plus-VRT design for HPC, and R's `terra::rast()` reads VRTs. [Each rule runs its step in its own Python process (a command-line entry point to the step functions), not in Snakemake's own process.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="Snakemake run: blocks, which execute as threads of the main process"} (James Millington, in a Claude Code session, 2026-12-14.) Memory is then freed after each job, one failure does not stop the others, `--resources mem_mb` can keep memory-heavy layers from running together, and cluster executors work unchanged. The first rules (study area, clip, zones, 9 mask layers) ran on London SE on 2026-12-14 in 1 min 9 s on 4 cores: the clip and every mask are identical to R's and the zones are the same 9,701. With the distance, settlement, patch, enclosure and label rules added (39 jobs), the whole neighbourhood stage on London SE took 32 s on 4 cores on the laptop (2026-12-14), against about 13 minutes for R on the local workstation; the largest single job (straight distance to a woodland ember set) peaked at 2.0 GB. Settlement masks, patch area and enclosure are identical to R's, patch ids pick out the same patches one-to-one, and surface distances are identical within the 2,500 m cap. Straight distances and labels are still to compare, against the R copies on the local workstation; straight distances are expected to differ where R overestimates. Per-job time and memory are logged by Snakemake in `outputs/logs/benchmarks/<run>/`. The zone composition rule (42 s) matches R's table to float32 rounding (relative difference at most 1.5e-7). `analysis/compare_outputs.py` (functions in `src/ukrui/compare.py`, tested; a port of the since-removed `R/compare.R` plus patch-id matching) compares every Python output of a run with R's and writes `<run>/comparison/`: per-band and per-table summaries, reach and spotting threshold flips, and, for each band that differs, a Python-minus-R difference raster for QGIS. On London SE on the laptop (2026-12-14) all 28 bands with an R copy were identical and no cell changed side of a reach distance. On the local workstation, which also holds R's straight distances and patch labels, the Python pipeline ran in 2 min 38 s on 4 cores and the comparison added: patch labels identical to R's for all 40,397 patches; straight distances differ only as found before, where R's `terra::distance` overestimates. Most of the 5-7.5 million differing cells per band differ by under 1 mm (float rounding); 0.04-0.07% of valid cells differ by more, and every difference over 1 cm has R larger (up to 5.2 m for conifer sets, 6.8 m for woodland sets), moving 2 cells across the 200 m spotting distance for each woodland set. With this, every Python output reproduces R's except where R is known to be wrong. The full Python pipeline ran on England on the local workstation on 2026-12-14 (`england_rui_2022`, 43 jobs, 2 cores): 15 min 45 s wall, against R's 4 h 26 min for surface distances alone before it ran out of memory in patch labelling. Every layer job peaked at 7-11 GB (clip 10.6, enclosure and labels 9.7, surface distances 7.9-8.9, straight distances 7.5-8.3, patches and settlements 8.5); the run's largest process reached 22.4 GB, in the study-area or zone-selection step, which are not yet benchmarked. Longest jobs: zone composition 6 min 20 s, study area (dissolving and buffering the 44 FRS areas) 3 min 20 s, zone selection 2 min 21 s, surface distance for `veg_seminatural` 2 min 16 s. Against R's England outputs, the clip and all masks are identical and surface distances differ by at most 1.7 mm with no reach-threshold flips. England therefore needs no tiling for the current layers. James checked the England Python outputs in QGIS on 2026-12-14 and found nothing wrong. [The study area stays a dissolve of the FRS boundaries, built once per run and cached by Snakemake.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="an ONS England country boundary for the England run; a dissolved file prepared outside the pipeline; shapely coverage_union_all()"} (James Millington, in a Claude Code session, 2026-12-14.) The England dissolve (200 s, 22.4 GB) reruns only when the boundaries, the buffer or the rule change; a country boundary would save little of it (the coastline still has to be buffered) and might shift clip edge cells against R. [The Python port is accepted: Python becomes the only producer of raster outputs, under R's file names (`output_suffix` set to empty), R's targets read them as files, and the R raster code is deleted before any new layer is built.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="building new layers first and switching over later"} (James Millington, in a Claude Code session, 2026-12-14.) Each rule declares a memory estimate (`src/ukrui/resources.py`, fitted to the London SE and England benchmarks), so `snakemake --resources mem_mb=<limit>` runs as many jobs at once as fit. Under R's file names, with 8 cores and a 56 GB limit, England took 12 min 21 s on the local workstation (15 min 45 s with 2 cores) and London SE 2 min 38 s; the study area (3 min 17 s, 21.8 GB) and zone composition (about 6 min) are serial steps that more cores do not shorten. R's own outputs and targets stores were archived (`data/archive/r_raster_*_2026-12-14.tar`, to be kept outside the repository) and the last commit with the R raster code is tagged `r-raster-final`. The R raster code and the one-off comparison and benchmark scripts were then deleted (2026-12-14); `analysis/compare_outputs.py` now compares a trial Python run (`output_suffix: "_py"`) with the current outputs.

Still to do, roughly in order. [The Phase 1 work on London SE comes before tiling for England, which waits until validation shows which layers are needed.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="building tiled England processing now; doing both together"} [JM](https://console.nimbalyst.com/app/cite/claude-code/aef7525a-c65a-4870-890c-c3086b7e33b3/answer/toolu_016Z7ZZNRRVpFaQ2YShH46sb%7E0 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-14T09:10:59.319Z ctx='answering The England test showed the pipeline does not fit without tiling %28surface…' quote='Phase 1 first %28Recommended%29'") [The remaining neighbourhood layers come before the fixes to the built mask (roads, NoData as a barrier).]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="the roads diagnostic first; NoData as a barrier first"} [JM](https://console.nimbalyst.com/app/cite/claude-code/aef7525a-c65a-4870-890c-c3086b7e33b3/answer/toolu_016Z7ZZNRRVpFaQ2YShH46sb%7E3 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-14T09:10:59.319Z ctx='answering Next Phase 1 task: the major-roads-as-settlement diagnostic %286b%29 is queued,…' quote='Remaining layers first'")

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
6. **Tiling for England** (see the timing test below).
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

## England timing test

Run `england_rui_2022` on the local workstation, 2026-12-13/14: England's FRS areas plus a 5 km polygon buffer, 23,321 x 26,489 cells (618M, 11.6 times London SE) and 33,755 LSOAs. It was built in two stages: the surface distances first, then the rest. terra worked in chunks from disk rather than in memory.

| Step | Time | Note |
| --- | --- | --- |
| Clip and buffer | 3.2 min | 23 GB peak |
| Masks (veg, base, ember) | 12 min | |
| Class fractions, confidence | 2.3 min | |
| Surface distances (3 layers) | 4 h 26 min | 4.2 GB peak |
| Patch ids | failed | out of memory |

Chunked `gridDist` works but is slow. It ran on about two cores and was limited by CPU, not disk: it ran at the same speed with temp files on the SSD or the HDD. About every 52 s it wrote a 1.7 GB intermediate file and kept them all until the layer ended, so temp grew by about 2 GB a minute and peaked at about 440 GB. A first attempt with temp on the 1 TB system SSD was stopped after 1.5 hours to keep the disk from filling. `get_patches()` on the first England vegetation layer was killed by the kernel at 64 GB, about 7 minutes into the second stage. Steps after it (enclosure, labels, settlement masks) were not reached.

Lessons for any large run: put terra's temp directory on a large disk, set from the config or environment rather than hard-coded, and clear terra's temp files and call `gc()` after each layer, so temp space peaks at one layer rather than all of them. [Both fixes are made now, ahead of tiling.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="leaving them until the tiling work"} [JM](https://console.nimbalyst.com/app/cite/claude-code/aef7525a-c65a-4870-890c-c3086b7e33b3/answer/toolu_016Z7ZZNRRVpFaQ2YShH46sb%7E2 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-14T09:10:59.319Z ctx='answering Should I make the two small code fixes from the test now: terra temp folder set…' quote='Yes, now %28Recommended%29'")

[How should England be split into tiles that fit in memory, given that distances tile with about 1 km overlap (exact for d up to 125 m and S up to 200 m) but patch ids, patch area and enclosure need patches merged across tile edges or another labelling method?]{open by="James Millington" email=james.millington@kcl.ac.uk} James chose to decide this when England is next on the roadmap (2026-12-14). The Python port has since shown that patch labelling at least needs no tiling: `scipy.ndimage.label` plus `bincount` area (`src/ukrui/patches.py`; the benchmark script was later removed) labelled all three England vegetation layers in 30 s on the local workstation, peaking at 9.8 GB (about 3 s to label and 5 s for area per layer). On London SE it found the same patches and areas as R in every composite, at about 0.5 s per layer against R's 43.6 s for three (2026-12-14). The whole patch stage has since been ported (checked with a comparison script, later removed): on London SE the Python settlement masks, patch ids, area, enclosure and class-group labels are identical to R's, computed in about 12 s against about 8.4 minutes for the same R targets, peaking at 2.6 GB. On England the whole patch stage (settlements at three sizes, and ids, area, enclosure and labels for three composites) took 2 minutes 6 seconds and peaked at 17 GB with every input held in memory at once. Patches therefore need no tiling. The distance layers have been ported too (`src/ukrui/distances.py`, 2026-12-14). On London SE the capped surface distances are identical to R's wherever R is within the 2,500 m cap, with no cell crossing any reach threshold, in 28 s for three composites on the local workstation. On England the whole distance stage took 7 minutes 16 seconds and peaked at 25.6 GB: surface distances 3 minutes 6 seconds for three composites (R: 4 hours 26 minutes), straight-line distances about 1 minute per ember set. Against R's uncapped England surface distances, the Python layers differ by at most 1.7 mm within the cap (rounding, as R worked in chunks), with the same NoData and Inf cells and no cell crossing a reach threshold. With patches and distances both fitting in memory on the local workstation, England needs no tiling for the layers built so far; tiling would matter again only on smaller machines or for GB-wide or multi-year runs. [JM](https://console.nimbalyst.com/app/cite/claude-code/aef7525a-c65a-4870-890c-c3086b7e33b3/answer/toolu_016Z7ZZNRRVpFaQ2YShH46sb%7E1 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-14T09:10:59.319Z ctx='answering Patch layers %28ids, area, enclosure%29 cannot be tiled naively because patches…' quote='Decide later'") Options considered:

- **Wide-overlap tiles** (for example by FRS area, with 5-10 km overlap). Patch areas are exact for every threshold in use (2,500 ha at most), except for patches that touch a tile's outer edge, which are flagged as "at least" their measured area.
- **Tiles with edge merging.** Label patches per tile, then join ids across tile edges. Exact, but more code.
- **A leaner labeller**, such as `scipy.ndimage.label` (32-bit integers, about 2.5 GB for England). Exact and wall-to-wall, but it adds Python to an R pipeline.
