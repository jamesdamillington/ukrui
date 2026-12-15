---
id: 01M9WQKGMA4XNMJD61G587H7R5
order: 2000
status: draft
summary: Separating major roads from settlement (within vs between), roads as surface-spread barriers, and the road-side ribbon problem; decisions and diagnostic results.
paths:
  - analysis/roads_diagnostic.py
---
How motorways and dual carriageways are separated from settlement, and whether they stop surface fire. Work in progress since 2026-12-15: two decisions are made, the rules are still being tested with `analysis/roads_diagnostic.py` on london_se_rui_2022. Road data: OS Open Roads ([Data](../Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ")).

## The problem

LCM maps major roads only in part: some stretches are built (20, 21), others grassland (verges, central reservation) or woodland where trees overhang, so a road is a broken line of built fragments. Fragments that pass the minimum settlement size become settlements, and where a road is continuous it joins towns into one patch (QGIS check, 2026-12-13). A smaller minimum size shows more of this rather than less. Effects on the four sub-types, as worked through on 2026-12-15:

- **Classic interface:** false urban edge along road fragments through farmland and woodland.
- **Intermix:** built fragments scattered along a corridor look like fine-scale mixing, raising focal built and Urban shares.
- **Isolated interface:** hit hardest, since small built patches amid vegetation are what road fragments, junctions and service areas look like at 0.4-1 ha.
- **Interface islands:** road fragments count as enclosing settlement (a field inside a junction loop looks like an island), and joined towns inflate enclosing settlement size.

## Decisions so far

[Built road cells between settlements are relabelled as road, while road cells within a settlement stay part of it, so roads never split a settlement.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="masking every major road cell out of built land"} (James Millington, in a Claude Code session, 2026-12-15.) Settlement size matters to several candidate rules. The first diagnostic masked every major road cell and split nearly all of London. Road geometry comes from OS, which is continuous; LCM only says which cells along it are built.

[Major roads can be a barrier to surface spread, as a config switch tested against roads being passable.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="roads always passable (verges carry fire); roads always a barrier"} (James Millington, in a Claude Code session, 2026-12-15.) Roads stay in the map because they can stop surface fire; fire crossing on embers is handled by spotting, as for rivers.

[Barrier roads are one cell wide, and surface spread may not step diagonally between two barrier cells that touch only at a corner.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="two-cell-wide road bands (might suit motorways, not dual carriageways or other roads)"} (James Millington, in a Claude Code session, 2026-12-15.) The path search currently copies `terra::gridDist`, which allows such diagonal steps, so a one-cell diagonal road would leak. Not yet implemented; the change would likely apply to every barrier type, since one-cell rivers and NoData leak the same way.

[Touching non-road built land is not enough to make a road cell within a settlement.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="the adjacency rule"} (James Millington, in a Claude Code session, 2026-12-15: "too much road is defined as within settlement".) Wherever LCM maps a road wider than the OS footprint, the leftover built cells beside it make the road touch built land, even in open country.

## Rules tested

A road cell is a built cell within a footprint of the selected roads (all motorway; A-road dual carriageway, collapsed dual carriageway and slip roads), with half width 12.5 or 25 m either side of the centreline. Rules for "within a settlement":

- **adjacent:** touches non-road built land (rejected, above).
- **closing:** inside a morphological closing of non-road built land by a disc of radius 50 or 100 m, so built land must lie on both sides. A road crossing a narrow vegetation wedge counts as within, which may join a town across it and lose intermix (James's concern).
- **BUA:** inside an ONS Built Up Area 2022 polygon (see below).

Share of built road cells classed between settlements, London SE (2026-12-15):

| Rule | Footprint | Motorway | A road |
|---|---|---|---|
| adjacent | 12.5 / 25 m | 10% / 48% | 5% / 16% |
| closing 50 m | 12.5 / 25 m | 51% / 81% | 27% / 37% |
| closing 100 m | 12.5 / 25 m | 37% / 68% | 19% / 25% |
| BUA | 12.5 / 25 m | 85% / 85% | 33% / 31% |

BUA ignores LCM, so footprint width does not change it; it also splits off the most settlement area (7,628 ha of 5 ha settlements at 25 m, against 5,729 ha for closing 50 m), probably because villages under 20 ha have no polygon. London stays whole under every rule, losing about 1% of its area. In a QGIS check at 0.4 ha, James found closing at 50 m with a 25 m footprint did best on motorways (2026-12-15); dual carriageways not yet checked. [Which rule decides that a road cell is within a settlement, and with what footprint width per road class?]{open by="James Millington" email=james.millington@kcl.ac.uk} Closing needs only LCM and OS roads, so it carries over to other LCM years; BUA exists for earlier years only as the 2011 version on a 50 m grid.

ONS Built Up Areas 2022 are built from OS topographic data on a 25 m grid, at least 20 ha each, and are no longer merged across gaps of 200 m or less as in 2011 ([OS technical specification](https://docs.os.uk/os-downloads/products/areas-and-zones-portfolio/os-open-built-up-areas/os-open-built-up-areas-technical-specification/feature-types/built-up-areas "cite"); [ONS Geoportal](https://geoportal.statistics.gov.uk/datasets/ons::built-up-areas-december-2022-boundaries-gb-bgg/about "cite"), checked 2026-12-15). The 2011 rules counted roads with built land on one or both sides, or linking built-up sites under 200 m apart, as built-up ([ONS 2011 methodology](https://www.nomisweb.co.uk/articles/news/files/builtupareas_userguidance.pdf "cite")); whether 2022 keeps this was not confirmed. File: `data/Boundaries/BUA_2022_GB/` (2,215 polygons in the London SE extent, 20.1 to 8,112 ha).

## Ribbons beside the road

Where LCM maps a road wider than the footprint, built strips survive beside it. At 5 ha they mostly drop out; at 0.4-1 ha they remain false settlements, and pieces detached by relabelling include both ribbons and real hamlets. James proposed telling them apart by shape (2026-12-15): real settlements are rounder, ribbons long and narrow. Perimeter:area itself rises for any small patch, so the diagnostic measures size-free shape instead, for every settlement touching the footprint:

- **shape index:** perimeter / (4 × √cells), 1 for a square;
- **elongation:** long to short axis of the patch's cells;
- **share near road:** share of cells within 50 m of the footprint.

Two patches James marked (closing 50 m, 25 m footprint, 0.4 ha): a ribbon (1.5 ha) scored shape index 3.3, elongation 8.4 and share near road 1.0; a real settlement (2.1 ha) scored 1.4, 1.7 and 0.42. Across all 1,323 patches the shape measures alone overlap (median shape index 1.8 for both kept and detached), while share near road separates better (median 0.74 detached, 0.23 kept). `analysis/roads_ribbons.py` then compared four candidate rules, each stated as a corridor width so it can be judged on the map: at least 90% of the patch within 50, 75 or 100 m of a road centreline, and at least 80% within 75 m with elongation 3 or more. On London SE they relabel 283 to 499 of the 1,323 patches touching the footprint (290 to 607 ha). [A settlement patch touching the road footprint is a road-side ribbon, and is relabelled as road, if at least 90% of its cells lie within 50 m of a selected road centreline.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="90% within 75 m; 90% within 100 m; 80% within 75 m with elongation 3 or more; shape index or elongation alone"} (James Millington, in a Claude Code session, 2026-12-15: "90%+ within 50 m is the only rule that does well at including road and excluding hamlets".) Judged in QGIS with closing 50 m, a 25 m footprint and 0.4 ha settlements; the looser rules took real hamlets. It relabels 283 patches (323 ha), including the ribbon James marked and not the settlement. With a 25 m footprint, 50 m from the centreline is one cell beyond the footprint edge, so the threshold should be revisited if the footprint width changes.

## Roads as barriers: still to decide

From the fire-spread side (2026-12-15). Roads stop fire across them but carry it along them: verges and embankments are fuel and a major ignition source, which a direction-free distance can only approximate as a one-cell barrier line with verge vegetation either side. Questions:

- [Should road-line cells that LCM maps as vegetation (about half of them) count as barrier rather than vegetation, at least in the distance search?]{open by="James Millington" email=james.millington@kcl.ac.uk} Otherwise the barrier has gaps wherever LCM mapped a verge.
- [Should barrier roads split vegetation patches?]{open by="James Millington" email=james.millington@kcl.ac.uk} Verges link parks to the countryside along roads, so a park reads as a wedge (intermix) rather than an island.
- [Should road barriers count in enclosure?]{open by="James Millington" email=james.millington@kcl.ac.uk} Enclosure leaves barrier sides out of the denominator, so a park between houses and a motorway would score higher, and a field inside a junction loop would have no value.
- Viaducts: OS Open Roads flags tunnels but, in the London square, no roads on bridges, so a viaduct over a valley would be a false barrier.
- Single-carriageway A roads (about 7 m) are far narrower than a cell; whether they act as barriers is doubtful.
- Relabelled road cells are neither settlement nor vegetation, so zone composition probably needs a road category.

For classic interface, a barrier road shields houses from vegetation on its far side; edge length counts sides, so it is unaffected.
