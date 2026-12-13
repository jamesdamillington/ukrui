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

[The R stack is terra, sf, exactextractr, dplyr and ggplot2, run through targets.]{decided by="James Millington" on=2026-12-01} The code is in [ukrui](https://github.com/jamesdamillington/ukrui). The zone-composition stage is built and tested. In the pixel-level (neighbourhood) stage, masks and distance layers run in the pipeline and their outputs were checked in QGIS (2026-12-02); patches, focal share, edge length and zone summaries are still to build. Inputs are on [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ"). The layers, their order and the steps to a full England run are on [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51").
