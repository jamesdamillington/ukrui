---
id: 01M8RE9GB6K98HBZERW81STD40
order: 2500
status: current
summary: Aims, research questions, phases and the pipeline at a glance.
---
The project characterises the UK rural-urban interface (RUI) relevant to wildfire risk, by summarising UKCEH Land Cover Map rasters to LSOA polygons and linking the results to census and socioeconomic data. It builds on the Radeloff WUI framework and [Schug et al. 2023](https://doi.org/10.1038/s41586-023-06320-0 "cite"), adapted to UK land cover and administrative units. It is exploratory and unfunded (from 2026), run by James Millington. Terms are defined in the [Glossary](Overview/Glossary.md "id=01MABVS8VKAV81ZRJAXC51DGZR"), a child page of this one.

The end product is a schema for testing which combinations of thresholds and adjacency rules best match UK fires since 2013, judged not only by area burned or properties lost but also by firefighting resource used.

## Research questions (draft, revised 2026-12-18)

Revised on 2026-12-18 from the 2026-11-30 draft: RQ1 now asks how well existing definitions suit the UK and what more flexible ones could replace them (it asked only how to turn the four RUI types into rules); RQ2 adds robustness to the zones used; RQ3 adds critical infrastructure and other values at risk. Season and fire weather stay as sensitivity analyses rather than research questions, because existing WUI and RUI definitions do not include them; arable land, whose fire relevance varies through the year, is covered by RQ1's question of which land counts as vegetation.

- **RQ1 Operationalisation:** how well do existing WUI and RUI definitions suit UK land cover and settlement patterns, what more flexible definitions could be used instead, and how sensitive is the RUI to parameter choices, including which land counts as vegetation (for example arable and improved grassland)? See [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5").
- **RQ2 Validation:** which definitions best explain where fires occurred in England 2013-2023, after accounting for ignition pressure; do the rankings differ for all vegetation fires, NFCC-qualifying fires and high-resource fires; and do they hold when the zones change (LSOAs, regular grid cells)? See [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9").
- **RQ3 Exposure:** how much population, housing, critical infrastructure and other values at risk lie in each RUI type, and how does exposure vary with deprivation and demographics?
- **RQ4 Change:** how has the RUI changed since 2007, and has fire activity tracked it? (Phase 2 or later.)

## Phases

[Zones are LSOA 2021 (England). Phase 1 covers all of England, with Greater London and the six bordering fire and rescue service areas (London SE) as a first test area; Phase 2 is a later project, also for England.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-18 over="Phase 1 London and surrounding counties, Phase 2 England"} This corrects the 2026-12-01 wording, which had Phase 1 as London and the surrounding counties only.

- **Phase 1:** England, LCM 2022 throughout, LSOA 2021 zones; London SE used first to develop and check rules (extent decided 2026-12-13, see [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ")). Uniform zones (grid cells or hexagons) are compared with LSOAs within Phase 1 (see [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9")).
- **Phase 2 (later project):** England, year-matched LCM (2007, 2015, 2019, 2022), possibly other zonings.

## Approach

```mermaid
flowchart LR
  LCM[LCM 25 m raster] --> COMP[Zone composition]
  LCM --> PIX[Pixel layers: masks, edge distance, focal share, patches]
  PIX --> SUM[Zone summaries]
  LSOA[LSOA 2021 zones] --> COMP
  LSOA --> SUM
  SUM --> DEF[Candidate RUI definitions]
  DEF --> VAL[Validation against fires]
  FIRE[IRS and LFB incidents] --> VAL
  CENSUS[Census and IMD] --> VAL
  DEF --> EXP[Exposure profiles]
  CENSUS --> EXP
```

### Python for rasters, R for analysis

[The raster analysis (clip, masks, distances, patches, enclosure, focal and edge layers, and their zonal summary to LSOAs) moves to Python, and R is kept for analysing its outputs (classification sweep on tables, validation, exposure, figures); each R raster file is deleted once its Python replacement reproduces its outputs.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="keeping everything in R; Python for the patch stage only"} (James Millington, in a Claude Code session, 2026-12-14.)

- **What it replaced:** the all-R stack decided on 2026-12-01 (terra, sf, exactextractr, dplyr and ggplot2, run through targets). It was used until the switch-over on 2026-12-14, when the R raster code was deleted (last in git tag `r-raster-final`).
- **Why:** raster performance. The England timing test (see [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51")) showed that terra could not run England on 64 GB:
  - it holds rasters in memory as 8-byte values;
  - it copies them on every operation;
  - its key functions run on one thread.

  numpy keeps masks at 1 byte and ids at 4, and numba compiles the custom cell loops (enclosure, bounded distance, patch statistics) to multi-threaded machine code without C++.
- **Why R stays:** validation and census work, where R's statistics packages (spatial block cross-validation, GAMs, mixed models) are stronger.

### How the two halves meet

- Only through files: GeoTIFFs (stacked as VRTs) and a long per-LSOA table, read by R targets as file targets.
- `config/config.yml` is read by both.
- Fire data enters only the R validation stage, so data agreements on incident data affect only that stage.

### Ready for a cluster

The Python stage can run on an HPC cluster (such as King's CREATE) if Phase 2 needs it:

- a conda environment file, or an Apptainer image built from it, needs no root access, unlike the r2u setup;
- each job is a pure function of the config and its inputs, so Snakemake can run it locally, in parallel or as a cluster job;
- paths and scratch space come from the config or environment variables;
- if tiling is ever needed, tiles can be written as separate files joined by a virtual mosaic. England has not needed it so far.

### Status (2026-12-14)

- **Built:** the Python pipeline (`src/ukrui`, run by Snakemake; code in [ukrui](https://github.com/jamesdamillington/ukrui)) builds:
  - the clip, zone composition and masks;
  - distances;
  - settlement masks;
  - vegetation patches with area, enclosure and labels;
  - urban edge layers;
  - focal shares.

  R's `_targets.R` reads these files.
- **To build:** zone summaries, RUI type classification and validation.
- **Elsewhere:** inputs are on [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ"); the layers, their order and the steps to a full England run are on [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51").
