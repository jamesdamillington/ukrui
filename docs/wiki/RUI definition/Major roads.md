---
id: 01M9WQKGMA4XNMJD61G587H7R5
order: 2000
status: draft
summary: Separating major roads from settlement (within vs between), roads as surface-spread barriers, and the road-side ribbon problem; decisions and diagnostic results.
paths:
  - analysis/roads_diagnostic.py
---
How motorways and dual carriageways are separated from settlement, and whether they stop surface fire. Work in progress since 2026-12-15: the rules below are settled or chosen for testing; hole-filling and the barrier details are still to build or decide. Tested with `analysis/roads_diagnostic.py` and `analysis/roads_ribbons.py` on london_se_rui_2022. Road data: OS Open Roads ([Data](../Data.md "id=01M8RE8DSK1BDPQ67SSWPNRMJZ")). Terms are defined in the [Glossary](../Overview/Glossary.md "id=01MABVS8VKAV81ZRJAXC51DGZR").

## Major road rules in brief

A plain-language summary (agreed with James, 2026-12-15); the decisions, evidence and open questions are in the sections below.

The same rules apply to motorways and to A-road dual carriageways (dual carriageway, collapsed dual carriageway and slip roads), so "motorway" below reads as either. Single-carriageway A roads are not treated: LCM rarely maps them as built.

**1. Which cells are motorway.** Any built cell whose centre lies within 25 m of a motorway centreline in OS Open Roads is a motorway cell. That covers all motorway types (main carriageway, slip roads, roundabouts); tunnels are left out. Cells LCM maps as grass or trees along the motorway are left as they are. *(Setting: 25 m, chosen by James from a QGIS check.)*

**2. Motorway inside a town stays town.** A motorway cell stays part of the settlement if it lies in a gap between built-up areas narrower than about 100 m. The test (a morphological closing) works on the built land other than the road, in two steps:

- **Grow:** every built-up area is expanded outwards by 50 m in all directions. Where two built-up areas face each other across a gap of less than about 100 m, the expanded areas meet and the gap fills in.
- **Shrink:** everything is shrunk back by 50 m. Open edges return to where they were. A filled gap stays filled, because it is now inside the built area rather than at its edge.

Motorway cells inside a filled gap count as within the settlement. This test never turns non-built cells into built ones; a motorway kept as settlement only joins the town where built land touches it. In practice:

- **Motorway through a town:** houses on both sides, closer than about 100 m. The gap fills, so the motorway stays part of the town and doesn't split it.
- **Motorway along a town's edge:** houses on one side, fields on the other. Nothing on the far side to meet, so no fill: the motorway becomes road, and the town's edge stays at its houses.
- **Motorway through countryside:** no built land nearby, so it becomes road.
- **Two towns less than about 100 m apart with only a motorway between them:** the gap fills, so they join into one settlement. 100 m is narrow enough that this seems acceptable.
- **Where a town's edge wraps around the motorway** (an L-shape or a bay), motorway cells inside the corner can also fill in, because the town lies on more than one side of them.
- **Verges between the motorway and the houses on both sides:** LCM already shows the town parted by non-built land, so the motorway cells kept as settlement form their own thin patch, which rule 4 then relabels as road.
- **Junctions made entirely of road inside a town** can be wider than about 100 m, so the closing alone cannot fill them. A last step fills holes: a group of road cells completely surrounded by settlement, with no other land in it, also stays settlement. A junction that holds a grass island or verges LCM maps as non-built, or that touches a park or open land, stays road: OS Open Roads does not record overpasses and underpasses well, so within settlements the rule defers to LCM.

*(Settings: 50 m radius, chosen by James from QGIS checks; 100 m tested worse on rural motorways and dual carriageways. Hole-filling not yet built.)*

**3. Motorway between towns becomes road.** Every other motorway cell is relabelled as road: no longer settlement, and not vegetation. So a stretch of motorway through countryside no longer counts as a settlement, no longer creates false urban edge, and no longer joins separate towns into one. *(Decided.)*

**4. Strips beside the motorway become road too.** LCM often maps a motorway wider than 25 m, which leaves strips of built land beside it. Any remaining settlement patch touching the motorway with at least 90% of its area within 50 m of the centreline is treated as part of the road, not as a settlement. Real hamlets and farms beside the motorway extend further from it, so they stay. *(Decided.)*

**5. The motorway can stop ground fire.** As an option that can be switched on or off, the motorway is a line one cell wide that surface fire can't cross, both between settlements and within them. Fire can't slip through diagonally where two road cells only touch at a corner. Fire crossing on embers is handled separately by spotting, as for rivers. *(Decided as a switch; not yet built.)*

**Barrier details (decided 2026-12-15):** road-line cells count as barrier even where LCM maps vegetation under them; barrier roads split vegetation patches; their sides are left out of enclosure, as for rivers (until 2026-12-18; now judged by what lies across the road, see RUI definition); bridges and viaducts are not represented (open data only, a known limitation). **Still to decide:** which road lines are barriers: motorways and A roads only, or more.

## The problem

LCM maps major roads only in part: some stretches are built (20, 21), others grassland (verges, central reservation) or woodland where trees overhang, so a road is a broken line of built fragments. Fragments that pass the minimum settlement size become settlements, and where a road is continuous it joins towns into one patch (QGIS check, 2026-12-13). A smaller minimum size shows more of this rather than less. Effects on the four RUI types, as worked through on 2026-12-15:

- **Classic interface:** false urban edge along road fragments through farmland and woodland.
- **Intermix:** built fragments scattered along a corridor look like fine-scale mixing, raising focal built and Urban shares.
- **Isolated interface:** hit hardest, since small built patches amid vegetation are what road fragments, junctions and service areas look like at 0.4-1 ha.
- **Interface islands:** road fragments count as enclosing settlement (a field inside a junction loop looks like an island), and joined towns inflate enclosing settlement size.

## Decisions so far

[Built road cells between settlements are relabelled as road, while road cells within a settlement stay part of it, so roads never split a settlement.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="masking every major road cell out of built land"} (James Millington, in a Claude Code session, 2026-12-15.) Settlement size matters to several candidate rules. The first diagnostic masked every major road cell and split nearly all of London. Road geometry comes from OS, which is continuous; LCM only says which cells along it are built.

[Major roads can be a barrier to surface spread, as a config switch tested against roads being passable.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="roads always passable (verges carry fire); roads always a barrier"} (James Millington, in a Claude Code session, 2026-12-15.) Roads stay in the map because they can stop surface fire; fire crossing on embers is handled by spotting, as for rivers.

[Barrier roads are one cell wide, and surface spread may not step diagonally between two barrier cells that touch only at a corner.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="two-cell-wide road bands (might suit motorways, not dual carriageways or other roads)"} (James Millington, in a Claude Code session, 2026-12-15.) The path search currently copies `terra::gridDist`, which allows such diagonal steps, so a one-cell diagonal road would leak. Implemented on 2026-12-15 for every barrier type, since one-cell rivers and NoData leak the same way (config `block_barrier_corners`; see [Raster codes](Raster%20codes.md "id=01M8VP0KN7G1MP3X4QRWRMEYCD") for its effect).

[Touching non-road built land is not enough to make a road cell within a settlement.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="the adjacency rule"} (James Millington, in a Claude Code session, 2026-12-15: "too much road is defined as within settlement".) Wherever LCM maps a road wider than the OS footprint, the leftover built cells beside it make the road touch built land, even in open country.

[A-road dual carriageways follow the same rules as motorways: a 25 m footprint, closing at 50 m, and the 90%-within-50 m ribbon rule.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="a 12.5 m footprint for A roads; closing at 100 m for A roads"} (James Millington, in a Claude Code session, 2026-12-15.) LCM maps A roads less fully than motorways, so the wider footprint keeps more of the road that is mapped between settlements; the 50 m closing did better on rural dual carriageways, and the ribbon rule again did best at taking road and leaving hamlets.

[After the closing, a hole in the settlements made entirely of road cells is kept as settlement (hole-filling), for every road class.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="filling road cells in any hole, including holes that also hold vegetation (holes_all); closing at 100 m for A roads only; leaving large urban junctions as road"} (James Millington, in a Claude Code session, 2026-12-15.) With a 50 m closing, large junctions inside London (wider than about 100 m) came out as road, while a 100 m closing filled them but joined more across gaps in the countryside; one rule for all classes was preferred, since OS road class is partly administrative (the A1(M) changes class along one road). Two forms were tested (25 m footprint, 50 m closing): filling only holes made entirely of road returned about 75 ha to settlement and left A-road duals 36% between; filling road cells in any hole returned about 500 ha and left 29% between. James chose the conservative form because OS Open Roads does not record overpasses and underpasses well, which matters most within settlements, so where LCM shows non-built land in a junction, LCM is kept. This refines the same day's decision to fill "groups of road cells completely surrounded by settlement".

[Motorways and dual carriageways within settlements are barriers to surface spread across them, as between settlements.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="barriers only between settlements"} (James Millington, in a Claude Code session, 2026-12-15.)

## Corridors along roads and railways

James Millington (in a Claude Code session, 2026-12-15): while major roads stop surface fire across them, the vegetation growing along them can carry fire along them, and the same may hold for railways, which have not yet been considered. This could matter most for intermix: roadside and railside fire carrying fire into settlements. LCM is likely too coarse to show these verges and embankments, and there are no good data on roadside or railside vegetation, so it would have to be represented from the road and rail vector data. [How should fire corridors along roads and railways into settlements be represented, and are they a kind of intermix or a fifth RUI type?]{open by="James Millington" email=james.millington@kcl.ac.uk} Deferred (James Millington, 2026-12-15): the four existing RUI types are defined first, and corridors are developed later.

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

BUA ignores LCM, so footprint width does not change it; it also splits off the most settlement area (7,628 ha of 5 ha settlements at 25 m, against 5,729 ha for closing 50 m), probably because villages under 20 ha have no polygon. London stays whole under every rule, losing about 1% of its area. In QGIS checks at 0.4 ha, James found closing at 50 m with a 25 m footprint did best on motorways and on rural dual carriageways (2026-12-15); the resulting rule, with hole-filling for large urban junctions, is recorded above. Closing needs only LCM and OS roads, so it carries over to other LCM years; BUA exists for earlier years only as the 2011 version on a 50 m grid.

ONS Built Up Areas 2022 are built from OS topographic data on a 25 m grid, at least 20 ha each, and are no longer merged across gaps of 200 m or less as in 2011 ([OS technical specification](https://docs.os.uk/os-downloads/products/areas-and-zones-portfolio/os-open-built-up-areas/os-open-built-up-areas-technical-specification/feature-types/built-up-areas "cite"); [ONS Geoportal](https://geoportal.statistics.gov.uk/datasets/ons::built-up-areas-december-2022-boundaries-gb-bgg/about "cite"), checked 2026-12-15). The 2011 rules counted roads with built land on one or both sides, or linking built-up sites under 200 m apart, as built-up ([ONS 2011 methodology](https://www.nomisweb.co.uk/articles/news/files/builtupareas_userguidance.pdf "cite")); whether 2022 keeps this was not confirmed. File: `data/Boundaries/BUA_2022_GB/` (2,215 polygons in the London SE extent, 20.1 to 8,112 ha).

## Ribbons beside the road

Where LCM maps a road wider than the footprint, built strips survive beside it. At 5 ha they mostly drop out; at 0.4-1 ha they remain false settlements, and pieces detached by relabelling include both ribbons and real hamlets. James proposed telling them apart by shape (2026-12-15): real settlements are rounder, ribbons long and narrow. Perimeter:area itself rises for any small patch, so the diagnostic measures size-free shape instead, for every settlement touching the footprint:

- **shape index:** perimeter / (4 × √cells), 1 for a square;
- **elongation:** long to short axis of the patch's cells;
- **share near road:** share of cells within 50 m of the footprint.

Two patches James marked (closing 50 m, 25 m footprint, 0.4 ha): a ribbon (1.5 ha) scored shape index 3.3, elongation 8.4 and share near road 1.0; a real settlement (2.1 ha) scored 1.4, 1.7 and 0.42. Across all 1,323 patches the shape measures alone overlap (median shape index 1.8 for both kept and detached), while share near road separates better (median 0.74 detached, 0.23 kept). `analysis/roads_ribbons.py` then compared four candidate rules, each stated as a corridor width so it can be judged on the map: at least 90% of the patch within 50, 75 or 100 m of a road centreline, and at least 80% within 75 m with elongation 3 or more. On London SE they relabel 283 to 499 of the 1,323 patches touching the footprint (290 to 607 ha). [A settlement patch touching the road footprint is a road-side ribbon, and is relabelled as road, if at least 90% of its cells lie within 50 m of a selected road centreline.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="90% within 75 m; 90% within 100 m; 80% within 75 m with elongation 3 or more; shape index or elongation alone"} (James Millington, in a Claude Code session, 2026-12-15: "90%+ within 50 m is the only rule that does well at including road and excluding hamlets".) Judged in QGIS with closing 50 m, a 25 m footprint and 0.4 ha settlements; the looser rules took real hamlets. It relabels 283 patches (323 ha), including the ribbon James marked and not the settlement. With a 25 m footprint, 50 m from the centreline is one cell beyond the footprint edge, so the threshold should be revisited if the footprint width changes.

## Roads as barriers

From the fire-spread side (2026-12-15). Roads stop fire across them but carry it along them: verges and embankments are fuel and a major ignition source, which a direction-free distance can only approximate as a one-cell barrier line with verge vegetation either side. Questions:

- [Road-line cells count as barrier, not vegetation, even where LCM maps vegetation under them.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="vegetation taking precedence, leaving gaps wherever LCM mapped a verge"} (James Millington, in a Claude Code session, 2026-12-15.) [Barrier road lines are motorways and dual carriageways (OS Open Roads formOfWay Dual Carriageway or Collapsed Dual Carriageway, with their slip roads); single-carriageway A roads are a sensitivity test.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="all A roads as the default; adding B and minor roads"} (James Millington, in a Claude Code session, 2026-12-15.) A literature review on roads as fuel breaks (2026-12-15) supports this. Grass fire experiments and reconstructions, mostly Australian, show roads of 4-6 m holding a head fire for only a few minutes, and well-kept 10 m breaks holding. UK guidance (Forestry Commission Technical Note FCTN3, 2002) asks for a break of 2.5 times flame length, normally 6-10 m. A one-cell road line at 25 m blocks spread whatever the road's real width, so choosing classes means choosing which real widths are wide enough. Single carriageways sit at the margin, and B and minor roads below it. Treating minor roads as barriers would mostly encode firefighting, since crews use roads as control lines, rather than fire spread. A Collapsed Dual Carriageway is a dual carriageway drawn as one centreline, because its two carriageways are close together; most motorways are drawn this way. Dual carriageways of any road class count, since width rather than class decides whether fire crosses; in the London (TQ) tile, B and minor roads hold about 150 km of collapsed dual carriageway against 1,011 km on A roads.
- [Barrier roads split vegetation patches.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="patches running across roads"} (James Millington, in a Claude Code session, 2026-12-15.) The reasoning is surface spread: a patch is a stretch of continuous fuel a surface fire can run through, and a barrier bounds it. Consequences: large-patch thresholds (classic and isolated interface) are judged on each side of a road, and wedges cut off from the countryside by a road behave like islands. Verges that link parks to the countryside along a road no longer join them.
- [Road barriers act like rivers in enclosure: their sides are left out of the denominator.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="road sides counting as enclosing settlement; road sides counting against enclosure"} (James Millington, in a Claude Code session, 2026-12-15.) A park between houses and a motorway is judged on its housing sides; a field inside a junction loop, bordered only by road, has no enclosure value.
- [Bridges and viaducts are not represented for now: the barrier uses open data only, and gaps for bridges are added later if results show they matter.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-15 over="OS MasterMap Highways (licensed); inferring bridges from river or railway crossings or a terrain model"} (James Millington, in a Claude Code session, 2026-12-15.) OS Open Roads flags only tunnels (about 500 links in GB, all "Road In Tunnel"; checked 2026-12-15), so a viaduct over a valley becomes a false barrier, and vegetation passing under a bridge is cut. A known limitation; it matters most for wedges along river valleys.
- In the pipeline since 2026-12-15 (config `neighbourhood: roads: barrier`, rule `road_lines`, `ukrui.roads.road_lines()`). Centrelines are burned one cell wide (8-connected), so a line seals only with the corner rule. Finding vegetation patches now applies the same rule as the path search: two cells touching only at a corner are not joined when both cells beside them are barrier. Line cells join the barrier mask, leave the vegetation masks, and leave settlement only after the size filter. On London SE the lines cover 128,227 cells: 47,563 on LCM vegetation, 80,230 on built land, 434 already barrier. veg_all goes from 4,412 patches to 6,833, and its largest patch from 1,460,351 ha (the whole countryside) to 194,166 ha; patches of 500 ha or more go from 15 to 66 (veg_improved_arable from 43 to 97). The corner rule alone, before roads, took veg_all to 4,526 patches. Pieces of countryside between motorways and towns are now patches of their own, so the island rules (enclosure, max_island_ha) need checking against them.
- Single-carriageway A roads (about 7 m) are far narrower than a cell; whether they act as barriers is doubtful.
- Relabelled road cells are neither settlement nor vegetation, so zone composition probably needs a road category.

For classic interface, a barrier road shields houses from vegetation on its far side; edge length counts sides, so it is unaffected.
