---
id: 01MABVS8VKAV81ZRJAXC51DGZR
order: 1000
status: current
owner: james.millington@kcl.ac.uk
summary: The project's terms, what each means here, what to avoid, and the literature each comes from; kept in sync with GLOSSARY.md.
paths:
  - GLOSSARY.md
---
The terms this project uses, what each means here, and what to avoid saying instead. Use them as defined here in the wiki, code comments, issues and papers. Where a term comes from the literature, the source is given; terms without a source are the project's own. How the RUI types are built from these terms is on [RUI definition](../RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5").

[This page and `GLOSSARY.md` at the repository root hold the same definitions and are kept in sync: a change to one is made in the other in the same commit.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-21 over="the wiki page as the only source, with GLOSSARY.md a pointer; deleting GLOSSARY.md"} [JM](https://console.nimbalyst.com/app/cite/claude-code/64e65409-5e97-48b1-a9dd-1797f55a9dd1/answer/toolu_01S6QgcV1mQF7DGgDmCdHVjM%7E0 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-21T08:32:31.388Z ctx='answering Two glossaries would exist: the root GLOSSARY.md %28built land, settlement,…' quote='Keep both in sync'")

## Land cover and cells

**Cell.** One 25 m cell of the LCM raster, which is the same thing as a pixel. Every raster layer shares the LCM cell grid ([LCM 2022](https://doi.org/10.5285/c9449bf5-b8f6-4a1c-b3eb-0d70575cba39 "cite")). *Avoid:* pixel.

**Built land.** Cells in LCM Urban (20) or Suburban (21). Built land includes gardens, urban parkland, allotments and derelict ground, according to the BAP Built-up Areas and Gardens habitat behind these classes ([LCM2022 product documentation](https://catalogue.ceh.ac.uk/documents/c9449bf5-b8f6-4a1c-b3eb-0d70575cba39 "cite"), Appendix 2). *Avoid:* urban (alone), developed land.

**Vegetation.** Land cover that is not built and is treated as potential fuel, as one vegetation composite defines it. LCM records land cover, not fuel properties (load, moisture, curing), so whether a class is fuel varies by season, notably for arable and improved grassland. The NFCC defines a wildfire as an uncontrolled vegetation fire, so the term matches UK operational use. *Avoid:* wildland (except when citing US WUI work), fuel (kept for attributes from a dedicated fuel dataset), natural areas, green space.

**Class group.** A named set of LCM classes, for example `heath_bog` (9, 10, 11). The class groups partition the 21 classes, following the LCM2022 product documentation ([LCM class key](../Data/LCM%20class%20key.md "id=01M8RF3ABE2Z9RF0SPZYD3F7N7")). *Avoid:* subtype, vegetation type.

**Vegetation composite.** A named set of class groups treated as vegetation for one definition. There are three, nested:

- `veg_seminatural`: woodland, semi-natural grassland, bracken, heath, bog and wetland. "Semi-natural" is used loosely here, since LCM woodland includes conifer plantations.
- `veg_no_arable`: adds improved grassland.
- `veg_all`: adds arable.

*Avoid:* wildland composite; narrow, broad or broadest.

**Barrier.** A cell that surface spread cannot cross. Barriers are water, the rock and sediment classes (LCM 12, 15-18), NoData (mostly sea) and the one-cell major-road lines from OS Open Roads. *Avoid:* firebreak (that means a managed feature).

## Settlement and patches

**Patch.** A group of touching cells of one kind, where cells touching at corners count as touching. Always say which kind: a settlement patch or a vegetation patch. *Avoid:* patch (alone), cluster.

**Settlement patch** (also **settlement**). A patch of built land, less the major-road cells relabelled as road, of at least a minimum settlement size. The minimum is a parameter (0.4, 1, 5 or 25 ha); 0.4 ha is just under LCM's 0.5 ha minimum mappable unit. Official schemes define settlements from addresses and population instead (Rural Urban Classification, [RUC 2021 methodology](https://guidebook.ukllc.ac.uk/_downloads/1aa2e3876e531089dc7a388eac88fdf6/RUC_2021_methodology.pdf "cite")), so LCM settlement patches will not match OS or ONS built-up areas exactly. *Avoid:* urban area, built-up area (an OS and ONS product), built patch.

**Settlement cell.** A built cell in a settlement patch of at least 0.4 ha. RUI types are assigned to settlement cells and vegetation cells.

**Town.** A settlement patch of at least the town minimum size: 200 ha by default, swept at 100, 200 and 300 ha. It is used only in the isolated interface rule. The RUC 2021 calls built-up areas urban from 10,000 people; 300 ha matches that in England, and 200 ha is typically 7,000 to 9,000 people. *Avoid:* town to mean any settlement.

**Vegetation patch.** A patch of the cells of one vegetation composite, whatever their LCM class. Each composite has its own patches. Under `veg_all`, most farmland forms one huge patch. *Avoid:* wildland patch, fuel patch.

**Large patch.** A vegetation patch of at least a minimum size L (no minimum, 50, 100 or 500 ha), used in the classic interface rule. In the US rule, the large patch is an area of at least 5 km2 that is at least 75% vegetated ([Schug et al. 2023](https://doi.org/10.1038/s41586-023-06320-0 "cite"), after Radeloff et al. 2005). Ours is a vegetation patch, so roads and scattered buildings break it.

**Island group.** Vegetation patches that face each other across a major road. The interface island test is applied to the group as well as to each patch.

**Label.** A vegetation patch's shares of the class groups, stored in `vegetation_patch_labels.csv`. Labels describe a patch; they never form patches of their own. [Label means a vegetation patch's class-group shares, not the RUI type a cell is given.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-21 over="label as the RUI type of a cell; avoiding the word for both"} [JM](https://console.nimbalyst.com/app/cite/claude-code/64e65409-5e97-48b1-a9dd-1797f55a9dd1/answer/toolu_01S6QgcV1mQF7DGgDmCdHVjM%7E1 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-21T08:32:31.388Z ctx='answering %27Label%27 has two meanings now. %28a%29 The RUI sub-type %28or not RUI%29 a cell gets…' quote='Label = class-group shares'") *Avoid:* label for a cell's RUI type.

**Structure.** A mapped address point from OS Open UPRN. Structures are used to count what is exposed in each RUI type (RQ3); RUI types themselves come from LCM cells. [Structures are for exposure only, not for identifying RUI types.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-21 over="structures as the unit for identifying isolated interface and intermix (GLOSSARY.md, 2026-12-01)"} [JM](https://console.nimbalyst.com/app/cite/claude-code/64e65409-5e97-48b1-a9dd-1797f55a9dd1/answer/toolu_01S6QgcV1mQF7DGgDmCdHVjM%7E3 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-21T08:32:31.388Z ctx='answering GLOSSARY.md defines %27Structure%27 as an OS Open UPRN address point and %27the unit…' quote='Exposure only'") *Avoid:* building, property, dwelling (unless residential classification is applied).

## Fire spread and neighbourhood measures

**Surface spread.** Fire moving through touching vegetation on the ground. Barriers stop it.

**Surface reach d.** The shortest path from a settlement cell to vegetation, measured in 8 directions around barriers. A settlement cell is in reach if this is at most d, swept at 25, 50, 75, 100, 125, 250 and 500 m (maps use 100 m; no default decided). The 75-125 m range follows the 100 m urban-edge distance used by Ordnance Survey ([OS, 2025](https://www.ordnancesurvey.co.uk/insights/how-location-data-supports-wildfire-preparedness-across-britain "cite")). Longer distances are tested because shorter ones missed more of the fires that damaged buildings in Norway and Sweden ([Medina et al. 2025](https://doi.org/10.1002/fam.3264 "cite")). *Avoid:* buffer, distance (alone).

**Spotting.** Ignition by embers carried ahead of the fire front, which can cross water and other gaps up to a spotting distance S. Not yet used in any definition. *Avoid:* ember spread; ember attack (except for structures).

**Ember-producing vegetation.** The vegetation treated as a source of spotting. Which classes belong to it is a parameter of a definition. *Avoid:* high-risk vegetation.

**Neighbourhood measure.** A measure, for each cell, of what surrounds it, computed for every cell before summarising to zones. Examples are surface reach, focal share and the area of the patch the cell is in. The neighbourhood stage is the step of the pipeline that computes them. *Avoid:* pixel stage; focal layer (focal share is only one kind); neighbourhood meaning a zone or LSOA.

**Window.** The circle of cells within a radius of a cell (100, 250 or 500 m), over which a focal share or edge ratio is computed. 500 m is the radius most window-based WUI studies use, including [Schug et al. (2023)](https://doi.org/10.1038/s41586-023-06320-0 "cite"), and [Carlson et al. (2022)](https://doi.org/10.1002/eap.2597 "cite") recommend it. *Avoid:* moving window (except when citing others), neighbourhood.

**Focal share.** The share of a window's valid cells (NoData left out) that are vegetation of one composite, or of another mask. *Avoid:* density.

**Urban edge.** The boundary between a settlement patch and vegetation, for one vegetation composite and minimum settlement size. It is stored per settlement cell as the number of cell sides facing vegetation. The closest precedent is the settlement-edge interface of [Pereira et al. (2018)](https://doi.org/10.14195/978-989-26-16-506_81 "cite"). *Avoid:* urban-rural edge, wildland edge.

**Edge ratio.** The length of urban edge in a window divided by the length of a straight edge through its centre (2r: 1,000 m for a 500 m window). It is near 1 for a clean edge and higher where settlement and vegetation interleave. The project's own measure; the nearest in the literature is the vegetation aggregation index of [Lampin-Maillet et al. (2010)](https://doi.org/10.1016/j.jenvman.2009.10.001 "cite").

**Enclosure.** The share of a vegetation patch's perimeter sides that border settlement patches of at least 5 ha. Sides on water, rock, NoData or the raster edge are left out of the count. A side facing a major road counts as whatever lies across the road. Used only for interface islands; the project's own measure.

**Settlement floor.** The share of all a vegetation patch's perimeter sides, barrier sides included, that border settlement patches of at least 5 ha. Default 0 (no floor).

## RUI types and definitions

**WUI (wildland-urban interface).** The US concept: where houses meet or intermingle with undeveloped wildland vegetation, split into interface and intermix ([Radeloff et al. 2018](https://doi.org/10.1073/pnas.1718850115 "cite"); USDA Forest Service et al. 2001, *Federal Register* 66(3): 751-754). Used only for US-derived work and the Schug-style benchmark.

**RUI (rural-urban interface).** The UK term used by the Forestry Commission for where settlement meets vegetation that can carry fire (FC written evidence to the EFRA wildfire inquiry, CWR0180, 2026). Here it is the union of the four RUI types. *Avoid:* WUI for this project's results.

**RUI type.** One of the four kinds of RUI: classic interface, intermix, isolated interface and interface island. The FC names the four as RUI sub-types, with definitions from Macie and Hermansen (2002), *USDA Forest Service General Technical Report SRS-55* ([fact sheet](https://urbanforestrysouth.org/products/fact-sheets/wildland-urban-interface-fact-sheets/varied-definitions/index_html "cite")). Each settlement cell in reach of vegetation, and each vegetation cell in reach of settlement, gets one RUI type, or not RUI. [The four kinds are called RUI types.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-21 over="RUI sub-type (the FC's term); subtype"} [JM](https://console.nimbalyst.com/app/cite/claude-code/64e65409-5e97-48b1-a9dd-1797f55a9dd1/answer/toolu_01S6QgcV1mQF7DGgDmCdHVjM%7E2 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-21T08:32:31.388Z ctx='answering The four classes are called %27sub-type%27 %28FC usage, most of the wiki%29, %27RUI type%27…' quote='RUI type'") *Avoid:* sub-type and subtype (except when quoting the FC); label.

- **Classic interface.** Settlement with a distinct edge against large areas of vegetation (Macie and Hermansen 2002, after Hughes 1987; the US "interface", which has a "clear line of demarcation", Federal Register 2001).
- **Intermix.** Settlement and vegetation mixed, with no clear line between them (Macie and Hermansen 2002; the US "intermix", Federal Register 2001). Here it also includes small settlement patches in reach of vegetation.
- **Isolated interface.** Small, remote settlement surrounded by vegetation (Macie and Hermansen 2002).
- **Interface island.** Vegetation enclosed by settlement (Macie and Hermansen 2002). The US "occluded" community, an island of fuel usually under 1,000 acres, is the same idea (Federal Register 2001). *Avoid:* island (alone, where it could mean any patch).

**Not RUI.** A settlement cell in reach of vegetation that passes none of the tests, or a vegetation cell within d of such a cell. Kept as a diagnostic code, outside the RUI. *Avoid:* other.

**Test.** One rule giving a pass or fail, such as the intermix test. The interface island test is decided for a whole vegetation patch (or island group), and the size thresholds for a whole settlement patch; the result then applies to every cell of the patch. All other tests are decided cell by cell.

**Type order.** The fixed order in which tests assign a RUI type: interface island, isolated interface, intermix, classic interface. A cell gets the first type whose test it passes. *Avoid:* label order.

**Parameter.** A value a definition must set, such as d, a vegetation composite or the enclosure minimum. Each parameter has a default and a list of sweep values. *Avoid:* setting (which has its own meaning, below).

**Definition.** One full set of parameter values. Applying a definition gives every cell a RUI type. *Avoid:* candidate definition (all definitions are candidates); rule set.

**Rule set.** A family of definitions built the same way. Three are to be compared:

- a Schug-style WUI, with fixed values;
- the four FC RUI types, with parameters swept;
- setting × form.

**Setting** and **form.** The two axes of the setting × form rule set (axes decided 2026-12-21; not yet built):

- **Setting** is a settlement patch's size class (hamlet, village, town or city, from patch area) crossed with its remoteness (near or far from a town of at least T ha, cut at D km), with swept cut points. Vegetation takes the setting of its nearest settlement. The England and Wales Rural Urban Classification is the nearest official scheme ([RUC 2021 methodology](https://guidebook.ukllc.ac.uk/_downloads/1aa2e3876e531089dc7a388eac88fdf6/RUC_2021_methodology.pdf "cite")).
- **Form** is where vegetation lies relative to the settlement patch: outside it (edge), interleaved with it or enclosed by it, from the classic, intermix and island tests only; size plays no part in form.

## Zones and validation

**Zone.** A polygon that results are summarised to: an LSOA 2021, or later a grid cell or hexagon. *Avoid:* neighbourhood, area (alone), reporting unit.

**Zone summary.** For one definition, the area of cells of each RUI type, and of cells passing each test, in each zone, with other cell measures (such as urban edge length) summed per zone. Zone summaries count cells, including for patch-level tests, so a patch crossing a zone boundary is split between the zones by area.

**Level.** A cell's result for one test, stored so that every swept value of the test's parameter can be applied later without recomputing anything. Instead of a pass or fail for one value, the level counts how many of the swept values the cell passes. Each test needs only one level per cell, because passing a strict value implies passing every looser one. For example:

- **Reach tests** (distance to vegetation, to a large patch or to an island patch): the number of swept d values within which the target lies. With d swept at 25, 50, 75, 100, 125, 250 and 500 m, a settlement cell 60 m from vegetation passes d = 75 m and every larger d, so its level is 5. A cell 600 m away has level 0.
- **Threshold tests** (vegetation share, edge ratio, classic minimum settlement size): the number of swept minimums the cell's value meets. With share swept at 50, 55, 60 and 65%, a cell in a window with 62% vegetation has level 3.
- **Isolation:** the number of swept distances by which the nearest town lies strictly further away. A settlement too large to be isolated is coded 254.

Applying a definition turns each level back into a pass or fail. The definition's value has a position in the sorted sweep, and the cell passes if its level reaches the level that position needs. For example, d = 100 m needs a reach level of at least 4. Levels are stored in the level table and are a computing device, not a measure to report. *Avoid:* score, rank.

**Level table.** For one vegetation composite, the area of cells with each combination of levels in each zone, settlement and vegetation cells apart (`outputs/<run>/level_table/<composite>.parquet`). A vegetation cell carries the levels of its nearest settlement cell. Every zone summary of a definition can be computed from it, with type order applied in R, so no raster is made per definition. Since 2026-12-22 it is summed from a raster of level codes, one code per combination of levels (`layers/level_codes/<composite>.tif`), so another set of zones needs only that sum.

**Validation sweep.** Computing zone summaries for every definition in the parameter space, then comparing how well each explains fire outcomes per zone, with spatial block cross-validation (see [Validation](../Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9")). Reporting the share of fires captured together with the RUI area stops a definition winning by covering everything (Dang et al. 2026, *Sustainable Cities and Society* 145: 107469). *Avoid:* fire sweep (informal); calibration.

**NFCC-qualifying wildfire.** A vegetation fire meeting at least one of these criteria: 1 ha or more burned, 4 or more appliances, 6 hours or more, or a serious threat to life, property or environment (National Fire Chiefs Council criteria; see [Validation](../Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9")).
