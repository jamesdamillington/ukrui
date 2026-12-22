---
id: 01M8RE9855TFG4VYTWD7M9VMQ9
order: 5000
status: draft
summary: How candidate RUI definitions will be tested against fire outcomes; not yet implemented.
---
How RUI definitions from [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5") are judged against observed fires (RQ2). The aim is to rank combinations of thresholds and adjacency rules by how well they explain where fires occurred in England 2013-2023, after accounting for ignition pressure. Fire data are described on [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ"). Nothing here is implemented yet. Terms such as definition, zone summary and validation sweep are used as defined in the [Glossary](Overview/Glossary.md "id=01MABVS8VKAV81ZRJAXC51DGZR").

## What counts as a fire worth explaining

The project is interested not only in fires with the greatest impact (area burned, properties lost) but in those that needed the most firefighting resource, since a well-resourced fire may have had little impact. Rankings are to be compared across three outcome sets: all vegetation fires, NFCC-qualifying fires, and high-resource fires.

An NFCC-qualifying wildfire meets at least one of: 1 ha or more burned, 4 or more appliances, 6 hours or more, or a serious threat to life, property or environment. The 1 ha criterion is unavailable in the LFB tier.

[The primary outcome is a binary NFCC-qualifying wildfire per LSOA-year; the secondary outcome is total appliance-hours per LSOA-year.]{decided by="James Millington" on=2026-12-01} This was an open question until 2026-12-01. How each criterion is computed still depends on the fields the IRS and LFB data hold (see [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ")).

- [Are the NFCC resource criteria an outcome filter, or a parameter tested in their own right (do definitions explain high-resource fires better than all qualifying fires)?]{open by="James Millington"}

[Should outcomes be split by season?]{open by="James Millington" email=james.millington@kcl.ac.uk} Raised on 2026-12-18. Spring fires burn dead grass and heather before green-up, and CCRA3 projects more spring days of high fire weather, which the Met Office thinks the models underpredict (Forestry Commission written evidence to the EFRA wildfire inquiry, CWR0180, 2026-05-14). Arable burns mainly in late summer, when crops have grown and dried, and at harvest (James Millington, in a Claude Code session, 2026-12-18); NFU Mutual farm-fire claims rose sharply in the dry summer of 2018 (FC *Wildfire investigation project report*, April 2023). Seasons may therefore favour different vegetation composites, while LCM is fixed through the year.

[Do broad composites such as `veg_all` explain fires on extreme fire-weather days, and narrower ones fires on ordinary days?]{open by="James Millington" email=james.millington@kcl.ac.uk} Raised on 2026-12-18. On 19 July 2022 fuels across the country dried out together (the FC evidence calls it "harmonisation"), and 14 major incidents were declared. Testable by splitting fires by fire weather or date.

Splitting fires by season or date leaves fewer fires in each split, which limits what can be tested, more so with many definitions; testing across the whole of England, not only London SE, keeps the numbers up (James Millington, in a Claude Code session, 2026-12-18).

Small fires take a large share of firefighting resource. Fires under 1 ha accounted for nearly 250,000 of about 540,000 hours of FRS time at wildfires in England from 2009/10 to 2020/21, and 86.6% of the nearly 13,000 fires meeting the national wildfire criteria in those years were small (FC investigation report, citing the FC's wildfire statistics for England). Appliance-hours, the secondary outcome, will therefore be dominated by many small fires rather than a few large ones.

## Ignition pressure

Census and deprivation variables enter as ignition-pressure covariates, so that a definition is not rewarded simply for picking out places where many people are near vegetation. Which covariates, and in what model, is not yet set. Two points from the FC *Wildfire investigation project report* (April 2023) bear on the choice:

- **Roads and access points.** In a case study of IRS fires around Swinley Forest, most fires were 0-100 m from built-up areas, 0-50 m from roads and 0-50 m from footpath access points (McMorrow et al. 2014), though the recorded locations are not guaranteed. This suggests roads and access points as covariates, and independently supports a reach of about 100 m. These drivers act within tens of metres, which bears on the choice of zones (see Zones and the MAUP).
- **Cause cannot filter fires.** IRS causes come from basic (Tier 1) investigations that need only a probable cause, and the shares of deliberate, accidental and unknown fires vary widely between authors and datasets; the cause of many fires is simply not known (James Millington, in a Claude Code session, 2026-12-18).

## Guarding against over-fitting

A standard random train/test split is not appropriate because of spatial autocorrelation.

[Validate with spatial block cross-validation by county or FRS area, and correct for multiple testing across the ~100-200 RUI definitions.]{decided by="James Millington" on=2026-12-01 over="a random train/test split"}

- [Which block unit: county or FRS area?]{open by="James Millington"}
- [Which multiple-testing correction, and is a held-out set (unused during selection) also needed?]{open by="James Millington"}
- [How should the parameter sweep be pruned or structured, given that one neighbourhood measure (settlement within reach of vegetation) now has 720 combinations (432 from 2026-12-02, when the fourth ember set was added; 324 after 0 ha was dropped from the minimum settlement sizes on 2026-12-08; 432 again after 0.4 ha was added on 2026-12-14; 720 since 250 and 500 m reach were added on 2026-12-16), above the ~100-200 assumed here?]{open by="James Millington" email=james.millington@kcl.ac.uk} Noted 2026-12-01 when the neighbourhood stage was designed ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")). Since 2026-12-21 computing is no longer the limit: the level table gives any definition's zone summary in R in under a second per composite on London SE (`rui_type_area()`, [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51")). The full factorial of the four RUI type tests is about 2 million definitions; varying one parameter at a time from the defaults gives about 29 per composite. The limit is now multiple testing and interpretation, not run time.

## Zones and the MAUP

[Are LSOAs suitable zones for capturing interfaces at settlement edges, or should non-administrative zones be used as well, and which?]{open by="James Millington" email=james.millington@kcl.ac.uk} Raised by James Millington on 2026-12-17 (in a Claude Code session): LSOA boundaries might follow settlement edges, an instance of the modifiable areal unit problem (MAUP). To be discussed further; nothing below is decided. RUI types are assigned per cell, so zones affect reporting and validation, not the RUI map.

**First look, London SE, 2026-12-17** (`src/ukrui/zone_alignment.py`, `analysis/zone_boundary_alignment.py`; not yet run for England). The edge of settlements of at least 5 ha was compared with the same edge moved 250-1,000 m in random directions. Results for `veg_all`; `veg_no_arable` is similar.

| Share of the edge | Actual | Moved |
| --- | --- | --- |
| Settlement and vegetation in different LSOAs | 8.2% | 4.0% |
| Within 50 m of a boundary | 33% | 30% |
| Within 100 m of a boundary | 47% | 46% |

- **Alignment is weak.** Boundaries follow edges about twice as often as chance, but over 90% of the edge has both sides in one LSOA.
- **Size matters more.** The middle 90% of LSOAs run from 9 to 863 ha, and the largest is 8,019 ha. The same edge can dominate one LSOA and vanish in another, and larger zones hold more fires simply by being larger.

**Draft plan** (suggested by Claude, for discussion):

1. England: keep LSOAs, because the IRS data are counts per LSOA and cannot be split reliably into other zones. Repeat at MSOA level to test scale.
2. London, where LFB incidents are points: rank definitions using LSOAs, regular grids of two or three sizes, and buffers around fires and matched control points. Similar rankings would support the LSOA results, though London may not represent rural areas.
3. Edge segments (about 1 km of edge with the land in reach on both sides): reporting only, because they change with the definition and so cannot compare definitions fairly.
4. Run the alignment check for England.

[Uniform zones (grid cells or hexagons) are compared with LSOAs within Phase 1, not left to a later phase.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-18 over="leaving uniform zones to a later phase"} This settles the question raised earlier the same day (in a Claude Code session) of whether regular zones should replace LSOAs where fire locations allow, if infrastructure drivers such as roads and access points are tested. Cell size, and hexagons or squares, were left open until 2026-12-22 (Zone sets, below). The reasoning, as set out by Claude:

- **For regular zones.** These drivers act within tens of metres, so a per-LSOA road length or density averages over zones of 9 to 863 ha and blurs the mechanism (an ecological fallacy risk). LSOA size follows population, so counts of fires, road length and access points all grow with zone area; equal-area cells give every zone the same exposure and a regular neighbour structure for spatial models and block cross-validation. Hexagons have equal distances to all six neighbours and no orientation bias; square cells nest exactly in the 25 m raster.
- **Against.** The England tier is fire counts per LSOA and cannot be moved to cells without fire locations, and census covariates exist only by OA or LSOA, so cells would need apportioning. Cells are therefore possible only where fire points exist (London, point 2 above) or with geocoded data from other services.
- **Within LSOAs**, the mechanism can be approximated by measures that build in the distance, such as vegetation within 50 m of a road and within reach of settlement.

**Zone sets (2026-12-22).** [Definitions are compared across zone sets: first LSOAs and BNG squares of 1 km and 500 m; hexagons, other square sizes, GHS-SMOD cells and MSOAs follow later.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-22 over="LSOAs only; comparing every definition cell by cell"} Zones are for comparing definitions and seeing where the RUI is robust; a cell-level map is made only for chosen definitions, for fire and rescue service users (James Millington, in a Claude Code session, 2026-12-22). Squares come first because LCM's 25 m cells sit on the BNG lattice: a 1 km square holds exactly 40 x 40 cells and a 500 m square 20 x 20, so no cell is split. Hexagons and LSOAs split cells, which exactextract handles with coverage fractions. Squares smaller than 500 m were set aside for now: at 250 m England has about 2.1 million squares, mostly of a single RUI type, which makes the sweep tables large. The England fire tier stays by LSOA (above), so the squares serve the sweep (RQ1) and the London validation.

[Grids come from existing tools, not a new package: BNG squares are generated in code with grid-reference IDs, and hexagons will come from `sf::st_make_grid()`.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-22 over="a separate zones repository with its own grid code; zone code built inside this project to split out later"} The geometry is a few lines with these tools, and Ordnance Survey publishes the BNG squares as reference files ([OS British National Grids](https://github.com/OrdnanceSurvey/OS-British-National-Grids "cite"), checked 2026-12-22). How zone sets are built in the pipeline is on [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51").

Squares at the coast and at the Welsh and Scottish borders are only partly in England: the rest is sea (no LCM data, nothing to burn) or land that lies outside the England-only fire data. [Every square that touches England is kept as a whole-square zone, only cells inside England are counted, and each square records its English land area; shares are taken of that land area, and any land-share threshold is left to the analysis as a sensitivity test.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-22 over="dropping squares below a land share in the pipeline; keeping only whole land squares; counting Welsh and Scottish cells (assigning squares by their centre)"} Sea and Wales or Scotland are treated alike, as outside. RUI types near the border are still judged with Welsh and Scottish settlements and vegetation in view, since the layers are built over the 5 km buffer; only the counting stops at the boundary. This settles the two questions on coastal and border squares raised earlier that day (James Millington, in a Claude Code session, 2026-12-22).

[An LSOA hex cartogram, with every LSOA one hexagon of the same size, is deferred.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-22 over="building it with the zone sets"} No public LSOA layout was found (checked 2026-12-22); the House of Commons Library publishes one for 2021 MSOAs ([uk-hex-cartograms-noncontiguous](https://github.com/houseofcommonslibrary/uk-hex-cartograms-noncontiguous "cite")). It would be for display only, made by an equal-count cartogram, a hex grid over it and a sparse assignment of LSOAs to hexagons.

[Should edge enter as density (edge length / zone area) or as length with area alongside?]{open by="James Millington" email=james.millington@kcl.ac.uk} James Millington asked on 2026-12-17 whether density could replace total length. Points to weigh:

- Density makes zones of different size comparable, so it suits maps and descriptive tables.
- It does not remove the MAUP. A village edge in a very large LSOA is diluted to almost nothing, and the chance of at least one fire still grows with zone area.
- A model with log edge length and log zone area as separate terms includes density as a special case (equal and opposite coefficients), so the data can show whether density is enough. Zones with no edge need separate handling, as log(0) is undefined.
- Edge length / settlement area, already planned for the classic rule, measures something else: how exposed the settlement is, not how much interface the zone holds.

Storing raw edge length and areas per zone keeps every option open.

## Independent checks

- [Should satellite burned area (EFFIS perimeters, Copernicus burned area) be used as an independent check on incident locations?]{open by="James Millington"} It could also find fires that never reach the IRS, such as those put out by land managers alone (James Millington, in a Claude Code session, 2026-12-18; see [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ")).

The reference sites (Wennington and Dagenham 2022, Wanstead Flats 2018) are for visual checks of candidate vegetation definitions, not validation: three points with no perimeters.

Related evidence: a 2025 preprint (Preece et al.) reports, using LCM, that small peri-urban fires dominate infrastructure exposure in England.
