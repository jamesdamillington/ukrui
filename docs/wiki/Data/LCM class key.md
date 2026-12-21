---
id: 01M8RF3ABE2Z9RF0SPZYD3F7N7
order: 1000
status: current
summary: The 21 LCM classes with their provisional group and vegetation composite.
paths:
  - R/lcm_classes.R
  - src/ukrui/config.py
  - config/**
---
A quick reference to the 21 UKCEH LCM classes (scheme `lcm2021_21class`, LCM 2017 onwards), with the class group each sits in and the vegetation composites that include it. Groups and composites follow the provisional grouping `provisional_v0` in `config/config.yml`; class names come from `lcm_class_table()` in `R/lcm_classes.R`. Both are provisional, since the vegetation classes are not decided (see [RUI definition](../RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")). Update this table when the grouping changes. Terms (class group, vegetation composite, barrier) are defined in the [Glossary](../Overview/Glossary.md "id=01MABVS8VKAV81ZRJAXC51DGZR").

Since 2026-12-16 the composites are nested: `veg_seminatural`, `veg_no_arable` (adds improved grassland) and `veg_all` (adds arable). The last column lists the composites that include each class.

| Code | Class | Group | Vegetation in |
| --- | --- | --- | --- |
| 1 | Deciduous woodland | deciduous_woodland | All three |
| 2 | Coniferous woodland | coniferous_woodland | All three |
| 3 | Arable | arable | veg_all only |
| 4 | Improved grassland | improved_grassland | veg_no_arable, veg_all |
| 5 | Neutral grassland | neutral_calcareous_grassland | All three |
| 6 | Calcareous grassland | neutral_calcareous_grassland | All three |
| 7 | Acid grassland (incl. bracken) | acid_grassland_bracken | All three |
| 8 | Fen | wetland | All three |
| 9 | Heather | heath_bog | All three |
| 10 | Heather grassland | heath_bog | All three |
| 11 | Bog | heath_bog | All three |
| 12 | Inland rock | bare_coastal | Never |
| 13 | Saltwater | water | Never |
| 14 | Freshwater | water | Never |
| 15 | Supralittoral rock | bare_coastal | Never |
| 16 | Supralittoral sediment | bare_coastal | Never |
| 17 | Littoral rock | bare_coastal | Never |
| 18 | Littoral sediment | bare_coastal | Never |
| 19 | Saltmarsh | wetland | All three |
| 20 | Urban | urban | Built |
| 21 | Suburban | suburban | Built |

Raster bands: 1 = class, 2 = per-parcel probability (0-100), 3 = parcel purity (0-100). NoData = 0.

Classes 12 and 15-18 (`bare_coastal`) and water (13, 14) are barriers to surface spread. So are two things that are not LCM classes: NoData (mostly sea, since 2026-12-15) and major road lines from OS Open Roads (since 2026-12-15). Settlement is built land (20, 21), less the major-road cells relabelled as road (see [RUI definition](../RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")).

Numbering: LCM codes differ from the BAP Broad Habitat numbers in Appendix 2 of the LCM2022 product documentation (`docs/pdfs/`). For example, BAP 10 Dwarf Shrub Heath is LCM 9 and 10, and BAP 9 Bracken has no LCM class (it is merged into Acid grassland, 7).

Observed (London 2022, 2026-11-30): classes 5-7 are almost absent, because LCM puts most grassland, parks included, in class 4.
