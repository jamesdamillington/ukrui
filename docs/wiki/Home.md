---
id: 01M8RE6G7AKB32KEXR9RVZEHPN
order: 1000
---
A record of methods decisions and open questions for a solo research project on the UK rural-urban interface (RUI) and wildfire risk, written for James Millington and the coding agents working in this repository. The project summarises UKCEH Land Cover Map data to LSOAs and tests which RUI definitions best explain where UK fires have occurred and how much firefighting they needed. Read [How we write this wiki](How%20we%20write%20this%20wiki.md "id=01M8RE7RQN61BKR3Y39DNB54YN") before editing.

## Start here

- [Overview](Overview.md "id=01M8RE9GB6K98HBZERW81STD40"): aims, research questions, phases and the pipeline at a glance
- [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ"): LCM, LSOA boundaries, census and deprivation, fire incidents; with the [LCM class key](Data/LCM%20class%20key.md "id=01M8RF3ABE2Z9RF0SPZYD3F7N7") for quick reference
- [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"): typology, vegetation classes, parameter space, neighbourhood stage
- [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51"): layers, their order and run times, what a change reruns, steps to England
- [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9"): outcomes, ignition pressure, cross-validation, independent checks
- [Decisions](Decisions.md "id=01M8REABK3JVV79NDN2HS4V1FQ") and [Open questions](Open%20questions.md "id=01M8REABKRXRV97VXJ8YM4SJJE"): indexes of everything marked across the pages

## Where things stand (2026-12-16)

- **Sub-type rules in progress.** `veg_no_arable` replaced `veg_improved_arable` and both London SE and England were rerun. A default intermix rule is set from London SE maps (500 m window, 60% vegetation, edge ratio 2), with vegetation taking the sub-type of the nearest settlement; the isolated rule is set from maps of England (under 20 ha, over 5 km from a town of 200 ha). Intermix is now mapped for all of England and stands as provisional, with airfields a known error. Next is the classic interface rule and its LSOA table.
- **Raster stage in Python.** The raster stage runs in Python (`src/ukrui`, run by Snakemake) and replaced the R pipeline on 2026-12-14, after reproducing its outputs except where R's straight distances overestimate. R's `_targets.R` reads the Python outputs for the analysis still to come. There are 217 Python tests (2026-12-16), plus R tests.
- **Neighbourhood layers complete.** All the planned neighbourhood layers are built for London SE (the first test area) and England:
  - the 5 km buffered clip, zone composition and masks;
  - surface-spread distances to vegetation and from settlement, and straight-line distances to ember sources;
  - settlement masks at 0.4, 1, 5 and 25 ha;
  - vegetation patches with area, enclosure and class-group labels;
  - urban edge layers;
  - focal shares of the vegetation composites and of LCM Urban.
- **Run times.** London SE runs in about 2 minutes on the laptop and England in about 12 minutes on a local workstation (64 GB). No England job needs more than 13.2 GB, so tiling looks unnecessary; it will be confirmed once the remaining steps are built ([Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51")).
- **Next:**
  - major roads masked out of built land (NoData became a barrier on 2026-12-15), before any England production run;
  - then zone summaries, sub-type classification and validation against fire data.
- **External input.** The Forestry Commission's UK Wildfire 2026 slides sketch the four RUI sub-types and ask for flexible, qualitative definitions. A fuller reply from Rob Gazzard is awaited ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")).

## Recent decisions

- 2026-12-18: interface islands: a road side counts as what lies across the road, and patches facing each other across major roads are judged as one group; maximum island size swept at 500, 1,000 and 2,500 ha ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-18: classic interface needs a settlement of at least 50 ha (swept 20, 50, 100 ha; smaller settlements in reach are intermix); settlement missed by all four rules is not RUI ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-18: Phase 1 covers all of England, with London SE as its first test area; Phase 2 is a later project, also for England ([Overview](Overview.md "id=01M8RE9GB6K98HBZERW81STD40"))
- 2026-12-18: uniform zones (grid cells or hexagons) are compared with LSOAs within Phase 1 ([Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9"))
- 2026-12-16: improved grassland stays in the vegetation definition and arable is tested separately from it, because WUI studies generally do not count arable as fuel ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-16: sub-types are assigned to paired settlement and vegetation layers, each test stored separately and labelled in the order island, isolated, intermix, classic ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-15: A-road dual carriageways follow the motorway rules; road cells surrounded by settlement stay settlement; major roads are barriers within settlements too. Open: road and rail corridors as a possible intermix sub-type or fifth RUI type ([Major roads](RUI%20definition/Major%20roads.md "id=01M9WQKGMA4XNMJD61G587H7R5"))
- 2026-12-15: major roads: built road cells between settlements become road, roads within settlements stay settlement; roads a switchable, one-cell barrier to surface spread; rules still being tested ([Major roads](RUI%20definition/Major%20roads.md "id=01M9WQKGMA4XNMJD61G587H7R5"))
- 2026-12-15: NoData is a barrier to surface spread ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-14: Python replaces the R raster stage, run by Snakemake with one rule per layer; R keeps the analysis ([Overview](Overview.md "id=01M8RE9GB6K98HBZERW81STD40"), [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51"))
- 2026-12-14: whether England needs tiling is confirmed after the remaining layers are built ([Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51"))
- 2026-12-14: Schug et al.'s 0.5% building-presence and 15% urban-character rules deferred (no building-level data); a focal share of LCM Urban is built as an exploratory layer instead ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-14: 0.4 ha added to the minimum settlement sizes, LCM's own floor (0.5 ha mapping unit), for isolated interface ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-14: urban edge stored per settlement cell as vegetation-facing sides plus the largest touching patch, so the large-patch threshold is applied at classification ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-14: the clip keeps every cell the buffer touches, as R did ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")); rasters, study areas and zones must be in metric CRSs ([Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ"))
- 2026-12-13: zones use full-resolution (BFC) LSOA 2021 boundaries ([Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ"))
- 2026-12-13: interface islands use enclosure by 5 ha settlements, swept at 0.7, 0.75 and 0.8; vegetation wedges connected to the countryside are intermix ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-13: the first test area (London SE, then called the Phase 1 extent) is Greater London plus the bordering fire and rescue service areas, clipped with a 5 km polygon buffer ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))

All [decisions](Decisions.md "id=01M8REABK3JVV79NDN2HS4V1FQ").

## Key open questions

- Which grassland classes are fire-relevant
- The rule that picks out vegetation wedges (decided to be intermix)
- Whether England needs tiling once all layers are built (probably not)
- Vegetation and urban share thresholds, and whether adjacency across zones counts
- Whether NFCC resource criteria are an outcome filter or a tested parameter
- How to harmonise 2013-2021 fires to LSOA 2021 boundaries
- Geocoded incident data outside London likely needs a data-access agreement
- Pruning the parameter sweep (432 reach combinations)

All [open questions](Open%20questions.md "id=01M8REABKRXRV97VXJ8YM4SJJE").
