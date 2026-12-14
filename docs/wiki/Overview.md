---
id: 01M8RE9GB6K98HBZERW81STD40
order: 2500
status: current
summary: Aims, research questions, phases and the pipeline at a glance.
---
The project characterises the UK rural-urban interface (RUI) relevant to wildfire risk, by summarising UKCEH Land Cover Map rasters to LSOA polygons and linking the results to census and socioeconomic data. It builds on the Radeloff WUI framework and [Schug et al. 2023](https://doi.org/10.1038/s41586-023-06320-0 "cite"), adapted to UK land cover and administrative units. It is exploratory and unfunded (from 2026), run by James Millington.

The end product is a schema for testing which combinations of thresholds and adjacency rules best match UK fires since 2013, judged not only by area burned or properties lost but also by firefighting resource used.

## Research questions (draft, 2026-11-30)

- **RQ1 Operationalisation:** how can the four RUI sub-types be turned into reproducible rules from national land cover data, and how sensitive is the RUI to parameter choices? See [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5").
- **RQ2 Validation:** which RUI definitions best explain where fires occurred in England 2013-2023, after accounting for ignition pressure, and do rankings differ for all vegetation fires, NFCC-qualifying fires and high-resource fires? See [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9").
- **RQ3 Exposure:** how much population and housing lies in each sub-type, and how does exposure vary with deprivation and demographics?
- **RQ4 (Phase 2 or later) Change:** how has the RUI changed since 2007, and has fire activity tracked it?

## Phases

[Zones are LSOA 2021 (England); Phase 1 covers Greater London and surrounding counties, Phase 2 all of England.]{decided by="James Millington" on=2026-12-01}

- **Phase 1:** Greater London and surrounding counties, LCM 2022 throughout, LSOA 2021 zones. The surrounding area is the fire and rescue service areas bordering London (decided 2026-12-13, see [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ")).
- **Phase 2:** England, year-matched LCM (2007, 2015, 2019, 2022), possibly other zonings.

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

[The raster analysis (clip, masks, distances, patches, enclosure, focal and edge layers, and their zonal summary to LSOAs) moves to Python, and R is kept for analysing its outputs (classification sweep on tables, validation, exposure, figures); each R raster file is deleted once its Python replacement reproduces its outputs.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="keeping everything in R; Python for the patch stage only"} (James Millington, in a Claude Code session, 2026-12-14.) This replaces the all-R stack decided on 2026-12-01 (terra, sf, exactextractr, dplyr and ggplot2, run through targets), which was used until the switch-over on 2026-12-14, when the R raster code was deleted (last in git tag `r-raster-final`). The reason is raster performance: the England timing test (see [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51")) showed terra's 8-byte in-memory rasters, copies on every operation and single-threaded functions cannot run England on 64 GB, while numpy keeps masks at 1 byte and ids at 4, and numba compiles the project's custom cell loops (enclosure, bounded distance, patch statistics) to multi-threaded machine code without C++. R keeps the validation and census work, where its statistics packages (spatial block cross-validation, GAMs, mixed models) are stronger. The two halves meet only through files: GeoTIFFs and a long per-LSOA table, both read by R targets as file targets, with `config/config.yml` read by both. The port is also built to run on an HPC cluster (such as King's CREATE) if Phase 2 needs it: a conda environment file (or an Apptainer image built from it) needs no root access, unlike the r2u setup; each tile is a pure function of the config and a tile id, so it can run as a loop, in parallel or as a cluster job array; paths and scratch space come from config or environment variables; and tiles are written as separate files joined by a virtual mosaic, so no step holds all of England in memory. Data agreements still decide where incident data can be processed, but fire data enters only the R validation stage. The code is in [ukrui](https://github.com/jamesdamillington/ukrui). The Python pipeline (`src/ukrui`, run by Snakemake) builds the clip, zone composition, masks, distances, settlement masks and vegetation patches with area, enclosure and class-group labels; R's `_targets.R` reads these files. Focal share (written and tested, not yet in the pipeline), edge length and zone summaries are still to build. Inputs are on [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ"). The layers, their order and the steps to a full England run are on [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51").
