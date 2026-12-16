---
id: 01M8RE9855TFG4VYTWD7M9VMQ9
order: 5000
status: draft
summary: How candidate RUI definitions will be tested against fire outcomes; not yet implemented.
---
How candidate RUI definitions from [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5") are judged against observed fires (RQ2). The aim is to rank combinations of thresholds and adjacency rules by how well they explain where fires occurred in England 2013-2023, after accounting for ignition pressure. Fire data are described on [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ"). Nothing here is implemented yet.

## What counts as a fire worth explaining

The project is interested not only in fires with the greatest impact (area burned, properties lost) but in those that needed the most firefighting resource, since a well-resourced fire may have had little impact. Rankings are to be compared across three outcome sets: all vegetation fires, NFCC-qualifying fires, and high-resource fires.

An NFCC-qualifying wildfire meets at least one of: 1 ha or more burned, 4 or more appliances, 6 hours or more, or a serious threat to life, property or environment. The 1 ha criterion is unavailable in the LFB tier.

[The primary outcome is a binary NFCC-qualifying wildfire per LSOA-year; the secondary outcome is total appliance-hours per LSOA-year.]{decided by="James Millington" on=2026-12-01} This was an open question until 2026-12-01. How each criterion is computed still depends on the fields the IRS and LFB data hold (see [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ")).

- [Are the NFCC resource criteria an outcome filter, or a parameter tested in their own right (do definitions explain high-resource fires better than all qualifying fires)?]{open by="James Millington"}

## Ignition pressure

Census and deprivation variables enter as ignition-pressure covariates, so that a definition is not rewarded simply for picking out places where many people are near vegetation. Which covariates, and in what model, is not yet set.

## Guarding against over-fitting

A standard random train/test split is not appropriate because of spatial autocorrelation.

[Validate with spatial block cross-validation by county or FRS area, and correct for multiple testing across the ~100-200 candidate RUI definitions.]{decided by="James Millington" on=2026-12-01 over="a random train/test split"}

- [Which block unit: county or FRS area?]{open by="James Millington"}
- [Which multiple-testing correction, and is a held-out set (unused during selection) also needed?]{open by="James Millington"}
- [How should the parameter sweep be pruned or structured, given that one neighbourhood measure (settlement within reach of vegetation) now has 720 combinations (432 from 2026-12-02, when the fourth ember set was added; 324 after 0 ha was dropped from the minimum settlement sizes on 2026-12-08; 432 again after 0.4 ha was added on 2026-12-14; 720 since 250 and 500 m reach were added on 2026-12-16), above the ~100-200 assumed here?]{open by="James Millington" email=james.millington@kcl.ac.uk} Noted 2026-12-01 when the neighbourhood stage was designed ([RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")).

## Independent checks

- [Should satellite burned area (EFFIS perimeters, Copernicus burned area) be used as an independent check on incident locations?]{open by="James Millington"}

The reference sites (Wennington and Dagenham 2022, Wanstead Flats 2018) are for visual checks of candidate vegetation definitions, not validation: three points with no perimeters.

Related evidence: a 2025 preprint (Preece et al.) reports, using LCM, that small peri-urban fires dominate infrastructure exposure in England.
