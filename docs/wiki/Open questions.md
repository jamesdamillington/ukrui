---
id: 01M8REABKRXRV97VXJ8YM4SJJE
order: 5500
status: current
summary: Index of open questions marked across the wiki, by page.
---
An index of the open questions marked across the wiki, grouped by page. Each question lives on the page it affects; when one is answered, change its mark to decided there and move its line to [Decisions](Decisions.md "id=01M8REABK3JVV79NDN2HS4V1FQ").

## [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")

- Which LCM classes count as vegetation
- Which grassland classes (4 vs 5-7) are fire-relevant
- Minimum vegetation share (10%, 25%, 50%)
- Minimum urban share, to keep remote moorland out
- Adjacency across zones or within-zone co-occurrence only
- Spatial arrangement metrics (landscapemetrics?)
- Spotting distances and ember-producing classes from the literature
- Spotting distance by vegetation subtype
- Rule that picks out vegetation wedges (intermix), and whether wedges are the same as road, rail and river corridors (both deferred, to be looked at together)
- How to separate intermix from classic interface (default rule chosen 2026-12-16; final thresholds and radius to come from the fire sweep)
- Whether the final isolated rule leaves out settlements less than 2 km from one of 100 ha or more (swept, off by default; James thinks it may well be used)
- Which infrastructure dataset flags airports and other infrastructure in reporting, and which kinds to flag (airports stay in the RUI, decided 2026-12-21)
- Whether to build the RUI types on two axes, setting crossed with form, rather than as four parallel types (both are built and compared; setting axis decided 2026-12-21)

## [Major roads](RUI%20definition/Major%20roads.md "id=01M9WQKGMA4XNMJD61G587H7R5")

- Road and rail corridors carrying fire into settlements: how to represent them, and whether they are a kind of intermix or a fifth RUI type (deferred until the four types are defined)
- LCM vector parcels through Environment Digimap; how parcel boundaries are made
- Quantitative criteria for the FC RUI types (asked of Rob Gazzard)

## [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9")

- NFCC resource criteria as outcome filter or tested parameter
- Spatial CV block unit: county or FRS area
- Which multiple-testing correction, and whether a held-out set is also needed
- Satellite burned area as an independent check
- Pruning or structuring the parameter sweep (432 combinations for one measure)
- Whether LSOAs suit interfaces at settlement edges, or other zones are needed too (MAUP; BNG 1 km and 500 m squares added as zone sets 2026-12-22)
- Edge density, or edge length with zone area alongside
- Coastal BNG squares: report the valid-cell share only, or drop squares below a threshold
- Border BNG squares: keep whole squares touching England, or count English cells only

## [Pipeline and roadmap](Pipeline%20and%20roadmap.md "id=01M9RC9KBDM0KX73J8DS3ZXZ51")

- How to tile England so patch layers fit in memory

## [Data](Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ")

- Whether RUI layers and LSOA summaries derived from LCM can be published openly under the UKCEH licence
- GHS-SMOD R2023A licence (GHSL site offline until 3 January 2027; check 4 January)
- LSOA 2011 vs 2021 for pre-2021 incidents
- IRS: LSOA code version
- IRS: meaning of `_d` in pump and vehicle counts
- IRS: damage-area bands vs the 1 ha criterion
- IRS: vegetation filter on OUTDOOR_LOCATION_TYPE and PropertyType
- LFB: AddressQualifier precision for outdoor fires
- Is OS Open UPRN affected by the AddressBase end of life
- Is OS NGD Built Address available through Digimap
- Archived Open UPRN releases for Phase 2 fire years
