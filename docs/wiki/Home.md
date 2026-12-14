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

## Where things stand (2026-12-13)

Phase 1 (Greater London and the bordering fire and rescue service areas, LCM 2022) has a tested raster stage in Python (`src/ukrui`, run by Snakemake; 120 Python and 18 R tests): the 5 km buffered clip, zone composition, masks, surface-spread and straight-line distances, settlement masks, and vegetation patches per composite with area, enclosure and class-group labels. It replaced the R raster pipeline on 2026-12-14 after reproducing its outputs (except where R's straight distances overestimate), and R's `_targets.R` now reads its files for the analysis. London SE runs in about 2 minutes on the laptop and England in 12 minutes 21 seconds on a local workstation (64 GB), so England needs no tiling for the current layers (details on [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51")). Next: focal share, NoData as a barrier and major roads, then edge length, zone summaries and sub-type classification.

Source data for the Phase 1 extent and for England are in place (2026-12-13): the GB LCM 2022 raster, FRS boundaries and BFC LSOA 2021 boundaries (see [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ")); The London benchmark is finished: the surface-distance rounding differences move no cell across a reach threshold. The pipeline now clips the GB LCM to each run's study area plus 5 km, and the Phase 1 run (`london_se_rui_2022`: 9,701 LSOAs) was built on the local workstation on 2026-12-13 in 12.5 minutes, peaking at 42.8 GB. Next: check its outputs in QGIS, then an England timing test on the local workstation, then focal share, edge length, zone summaries and sub-type classification. A naive estimate is about 125 GB of memory, so England will probably need overlapping tiles. After that come focal share, edge length, zone summaries and the island and sub-type classification, one file at a time. These are surface-spread-only definitions while the ember questions are with colleagues. Terms are defined in `GLOSSARY.md`.

## Recent decisions

- 2026-12-13: zones use full-resolution (BFC) LSOA 2021 boundaries, not super-generalised BSC ([Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ"))
- 2026-12-13: interface islands use enclosure by 5 ha settlements only, swept at 0.7, 0.75 and 0.8; vegetation wedges connected to the countryside are intermix ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-13: Phase 1 extent is Greater London plus the bordering fire and rescue service areas ([Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ")); the 5 km buffer is a polygon buffer of it ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-08: London benchmarked on the local workstation and compared with the laptop before England is run ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-08: enclosure is used only for interface islands, with settlements of at least 5 ha counting as enclosing (25 ha dropped 2026-12-13); islands are at most 2,500 ha ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-08: minimum settlement sizes 1, 5 and 25 ha (0 ha dropped); all area parameters in hectares ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-08: patches labelled with `landscapemetrics::get_patches()`, not `terra::patches()` ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-07: composites are `veg_seminatural`, `veg_improved_arable` and their union `veg_all`, replacing the nested scale ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-07: patches formed per composite; the 8 vegetation class groups are labels (shares), never separate patches ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))
- 2026-12-07: enclosure is the share of a patch's perimeter bordering settlement, leaving barrier and NoData sides out ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"))

All [decisions](Decisions.md "id=01M8REABK3JVV79NDN2HS4V1FQ").

## Key open questions

- Which grassland classes are fire-relevant
- The rule that picks out vegetation wedges (decided to be intermix)
- How to run England within 64 GB (tiling)
- Vegetation and urban share thresholds, and whether adjacency across zones counts
- Whether NFCC resource criteria are an outcome filter or a tested parameter
- How to harmonise 2013-2021 fires to LSOA 2021 boundaries
- Geocoded incident data outside London likely needs a data-access agreement
- Pruning the parameter sweep (432 reach combinations)

All [open questions](Open%20questions.md "id=01M8REABKRXRV97VXJ8YM4SJJE").
