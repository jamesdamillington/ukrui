---
id: 01M8RE6G7AKB32KEXR9RVZEHPN
order: 1000
---
A record of methods decisions and open questions for a solo research project on the UK rural-urban interface (RUI) and wildfire risk, written for James Millington and the coding agents working in this repository. The project summarises UKCEH Land Cover Map data to LSOAs and tests which RUI definitions best explain where UK fires have occurred and how much firefighting they needed. Read [How we write this wiki](How%20we%20write%20this%20wiki.md "id=01M8RE7RQN61BKR3Y39DNB54YN") before editing.

## Start here

- [Overview](Overview.md "id=01M8RE9GB6K98HBZERW81STD40"): aims, research questions, phases and the pipeline at a glance
- [Glossary](Overview/Glossary.md "id=01MABVS8VKAV81ZRJAXC51DGZR"): the project's terms, what each means here and where it comes from; pages use these terms
- [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ"): LCM, LSOA boundaries, census and deprivation, fire incidents; with the [LCM class key](Data/LCM%20class%20key.md "id=01M8RF3ABE2Z9RF0SPZYD3F7N7") for quick reference
- [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"): typology, vegetation classes, parameter space, neighbourhood stage
- [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51"): layers, their order and run times, what a change reruns, steps to England
- [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9"): outcomes, ignition pressure, cross-validation, independent checks
- [Decisions](Decisions.md "id=01M8REABK3JVV79NDN2HS4V1FQ") and [Open questions](Open%20questions.md "id=01M8REABKRXRV97VXJ8YM4SJJE"): indexes of everything marked across the pages

## Where things stand (2026-12-21)

- **All four RUI types have a provisional rule.** Classic interface, intermix, isolated interface and interface islands are each defined and mapped together for London SE and England (`analysis/map_rui_types.py`). The rules are summarised in a table at the top of [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"). Every threshold stays provisional until the sweep against fires, and those set on London SE maps still have to be checked across England.
- **Islands and roads settled for now (2026-12-18).** Major roads are taken out of settlement using OS Open Roads. A patch side facing a road counts as whatever lies across it, and patches facing each other across a road are tested as one group. England was rerun with these rules: under `veg_all` with a 50 ha classic minimum, there are 192,849 ha of island settlement, 184,274 ha of classic and 6,574 ha not RUI.
- **Known errors.**
  - Vegetation wedges that cut into towns have no rule yet; they are deferred until road and rail corridors are looked at.
  - The four rules are now pipeline layers summarised in a level table per composite, with type order applied in R for any definition (`R/rui_types.R`, 2026-12-21). On London SE, settlement per type matches the exploratory maps in every LSOA; vegetation differs by 0.1-1% per type, from settlement cells tied for nearest. England run 2026-12-21: settlement matches in every LSOA; ties move about 0.13% of all vegetation, net.
- **Three rule sets to compare.** These are a fixed Schug-style WUI benchmark, the four FC RUI types with their parameters swept, and a setting × form framework. They will be compared by LSOA and by uniform grid or hexagon zones. The setting axis was decided on 2026-12-21: settlement size (hamlet, village, town, city) crossed with remoteness from a town, with form taken only from the form tests ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"), Setting axis).
- **Pipeline.** The raster stage runs in Python (`src/ukrui`, run by Snakemake), with 303 Python tests and 81 R test expectations (2026-12-21). R's `_targets.R` reads its outputs. London SE runs in about 2 minutes on the laptop. England runs in about 12 minutes on a local workstation, with no job above 13.2 GB, so it needs no tiling so far ([Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51")).
- **Next:**
  - water bridging (100 m, decided 2026-12-21) in the settlement size layers, then rebuild the settlement layers and level table;
  - build the setting axis in R from the level table (more size levels to add), with RUC 2021 and GHS-SMOD comparisons;
  - England runs of the new layers, zone tables and level table on the local workstation;
  - definition sweeps in R (named parameter sets looped over `rui_type_area()`);
  - zone summaries, then validation against fire data.
- **External input.** The Forestry Commission's slides and written evidence name the four RUI types but give no criteria; a fuller reply is awaited. Questions on spotting (which vegetation produces embers, and over what distance) went to colleagues on 2026-12-18. Until they reply, definitions use surface spread only ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")).

## Recent decisions

- 2026-12-21: airports and airfields stay in the RUI (real structures beside vegetation); an infrastructure mask is to flag them in reporting ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-21: zone summaries use one level table per composite, with type order applied in R for any definition (option B) ([Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51"))
- 2026-12-21: spotting distance S 50, 100, 250, 500 m, ember sets conifer, conifer + heath_bog, woodland + heath_bog ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-21: island defaults: enclosure 0.75, no settlement floor, at most 2,000 ha (2,000 added to the sweep); zone summaries count cells, not patches ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-18: interface islands: a road side counts as what lies across the road, and patches facing each other across major roads are judged as one group; maximum island size swept at 500, 1,000 and 2,500 ha ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-18: classic interface needs a settlement of at least 50 ha (swept 20, 50, 100 ha; smaller settlements in reach are intermix); settlement missed by all four rules is not RUI ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-18: Phase 1 covers all of England, with London SE as its first test area; Phase 2 is a later project, also for England ([Overview](Overview.md "id=01M8RE9GB6K98HBZERW81STD40"))
- 2026-12-18: uniform zones (grid cells or hexagons) are compared with LSOAs within Phase 1 ([Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9"))
- 2026-12-16: improved grassland stays in the vegetation definition and arable is tested separately from it, because WUI studies generally do not count arable as fuel ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-16: RUI types are assigned to paired settlement and vegetation layers, each test stored separately, with the RUI type assigned in the order island, isolated, intermix, classic ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-15: A-road dual carriageways follow the motorway rules; road cells surrounded by settlement stay settlement; major roads are barriers within settlements too. Open: road and rail corridors as a possible kind of intermix or fifth RUI type ([Major roads](RUI%20definition/Major%20roads.md "id=01M9WQKGMA4XNMJD61G587H7R5"))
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
